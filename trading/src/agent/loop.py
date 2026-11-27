"""Orchestrator. Paper only. One Jev call per bar covers every active thesis."""
from __future__ import annotations

import datetime as dt
import json
import math
import random
from dataclasses import asdict
from pathlib import Path
from typing import Iterable, Iterator

from .broker import PaperBroker
from .config import CostModel, GateConfig, RiskLimits
from .escalation import Escalator, JsonlEscalator
from .jev_client import JevClient
from .policy import decide
from .risk import KillSwitch, Order, RiskLayer
from .schema import Thesis, compile_schema, parse_decision
from .sizing import IsotonicCalibrator, PayoffStats
from .state import BookUpdate, StateEngine


class Agent:
    def __init__(self, theses: list[Thesis], jev: JevClient, log_dir: str | Path,
                 starting_equity: float = 10_000.0, limits: RiskLimits = RiskLimits(),
                 gate: GateConfig = GateConfig(), costs: CostModel = CostModel(),
                 calibrator: IsotonicCalibrator | None = None, stats: PayoffStats = PayoffStats(),
                 bar_ms: int = 60_000, escalator: Escalator | None = None):
        self.theses = {t.symbol: t for t in theses}
        self.jev, self.limits, self.gate = jev, limits, gate
        self.calibrator, self.stats, self.bar_ms = calibrator, stats, bar_ms
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.engines = {s: StateEngine(s, bar_ms=bar_ms) for s in self.theses}
        self.broker = PaperBroker(starting_equity, costs)
        self.risk = RiskLayer(limits, KillSwitch(self.log_dir / "KILL_SWITCH"))
        self.escalator = escalator or JsonlEscalator(self.log_dir / "escalations.jsonl")
        self.schemas = {s: compile_schema(t) for s, t in self.theses.items()}

    # ---------- io ----------
    def _log(self, name: str, rec: dict) -> None:
        with (self.log_dir / name).open("a") as f:
            f.write(json.dumps(rec, default=str) + "\n")

    def _send(self, sym: str, qty: float, reduce_only: bool, reason: str, snap, ts: int) -> None:
        pf = self.broker.view(sym)
        v = self.risk.check(Order(sym, qty, reduce_only, reason), pf, snap, self.broker.qty(sym))
        self._log("orders.jsonl", {"ts": ts, "sym": sym, "req_qty": qty, "reason": reason,
                                   "allowed": v.allowed, "qty": v.qty, "risk": v.reason})
        if v.allowed and v.qty:
            f = self.broker.execute(sym, v.qty, ts)
            self._log("fills.jsonl", asdict(f))

    # ---------- events ----------
    def on_update(self, u: BookUpdate) -> None:
        if u.symbol in self.engines:
            self.engines[u.symbol].on_book(u)
            self.broker.mark(u)

    def on_bar(self, as_of: int) -> None:
        syms = [s for s in self.theses if s in self.broker.books]
        if not syms:
            return
        self.broker.roll(as_of)
        self.risk.update(self.broker.view(syms[0]))
        snaps = {s: self.engines[s].snapshot(as_of, self.broker.view(s)) for s in syms}
        today = dt.datetime.fromtimestamp(as_of / 1000, dt.timezone.utc).date().isoformat()

        # 1) kill switch: flatten everything, ask nothing
        if self.risk.kill.tripped:
            for s in syms:
                q = self.broker.qty(s)
                if q:
                    self._send(s, -q, True, "kill switch flatten", snaps[s], as_of)
            return

        # 2) per-position hard stops (code)
        for s in syms:
            q = self.broker.qty(s)
            if q:
                avg = self.broker.pos[s][1]
                adverse = (avg - snaps[s].mid) / avg if q > 0 else (snaps[s].mid - avg) / avg
                if adverse >= self.limits.stop_loss_pct:
                    self._send(s, -q, True, f"stop {adverse:.2%}", snaps[s], as_of)

        # 3) one batched Jev call for all finalists
        raw = self.jev.evaluate_many({s: snaps[s].to_prompt() for s in syms},
                                     [self.schemas[s] for s in syms])
        for s in syms:
            snap, th = snaps[s], self.theses[s]
            dec = parse_decision(raw.get(self.schemas[s]["id"]))
            pf = self.broker.view(s)
            code_rs = self.risk.code_risk_state(pf)
            act = decide(dec, th, code_rs, self.broker.qty(s), self.calibrator,
                         self.stats, self.gate, self.limits, today)
            self._log("decisions.jsonl", {
                "ts": as_of, "sym": s, "schema": self.schemas[s]["id"], "mid": snap.mid,
                "snapshot": asdict(snap), "decision": asdict(dec) if dec else None,
                "code_risk_state": code_rs, "action": asdict(act)})
            if act.escalate:
                self.escalator.escalate({"ts": as_of, "sym": s, "why": act.escalate_reason,
                                         "snapshot": snap.to_prompt(), "action_taken": act.kind})
            if act.kind == "exit":
                q = self.broker.qty(s)
                if q:
                    self._send(s, -q, True, act.reason, snap, as_of)
            elif act.kind == "enter":
                qty = act.side * act.fraction * pf.equity / snap.mid
                self._send(s, qty, False, act.reason, snap, as_of)


def run(agent: Agent, updates: Iterable[BookUpdate]) -> None:
    """Replay in ts_received order; fire on_bar(boundary) BEFORE any update past it."""
    next_bar = None
    for u in updates:
        if next_bar is None:
            next_bar = (u.ts_received // agent.bar_ms + 1) * agent.bar_ms
        while u.ts_received > next_bar:
            agent.on_bar(next_bar)
            next_bar += agent.bar_ms
        agent.on_update(u)


def synthetic_feed(symbol: str, start_ms: int, n: int, step_ms: int = 1000, px0: float = 100.0,
                   vol_ann: float = 0.6, seed: int = 0, spread_bps: float = 2.0) -> Iterator[BookUpdate]:
    rng = random.Random(seed)
    sig = vol_ann * math.sqrt(step_ms / (365 * 24 * 3600 * 1000))
    px = px0
    for i in range(n):
        px *= math.exp(rng.gauss(0, sig))
        h = px * spread_bps / 2e4
        bids = tuple((px - h - k * h, rng.uniform(1, 10)) for k in range(5))
        asks = tuple((px + h + k * h, rng.uniform(1, 10)) for k in range(5))
        t = start_ms + i * step_ms
        yield BookUpdate(symbol, t, t + rng.randint(5, 50), bids, asks)
