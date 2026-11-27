"""Hard risk layer. Deterministic. Takes no model input. Last call before every order."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path

from .config import RiskLimits
from .state import PortfolioView, Snapshot


class KillSwitch:
    """Persists to disk: a restart does NOT clear it. Only a human deletes the file."""

    def __init__(self, path: str | Path):
        self.path = Path(path)

    @property
    def tripped(self) -> bool:
        return self.path.exists()

    def trip(self, reason: str) -> None:
        if not self.tripped:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps({"reason": reason, "ts": time.time()}))

    def reason(self) -> str:
        return json.loads(self.path.read_text())["reason"] if self.tripped else ""


@dataclass(frozen=True)
class Order:
    symbol: str
    qty: float          # signed: + buy, - sell
    reduce_only: bool
    reason: str


@dataclass(frozen=True)
class Verdict:
    allowed: bool
    qty: float
    reason: str


class RiskLayer:
    def __init__(self, limits: RiskLimits, kill: KillSwitch):
        self.limits, self.kill = limits, kill

    # ---- authoritative risk posture (code, not model) ----
    def code_risk_state(self, pf: PortfolioView) -> str:
        L = self.limits
        dd = (pf.peak_equity - pf.equity) / pf.peak_equity if pf.peak_equity else 0.0
        dl = max(0.0, (pf.day_start_equity - pf.equity) / pf.day_start_equity) if pf.day_start_equity else 0.0
        gross = pf.gross_notional / pf.equity if pf.equity > 0 else float("inf")
        if self.kill.tripped or dd >= L.max_drawdown or dl >= L.max_daily_loss:
            return "reduce"
        used = max(dd / L.max_drawdown, dl / L.max_daily_loss, gross / L.max_gross_pct)
        return "near_limit" if used >= L.near_limit_frac else "safe"

    def update(self, pf: PortfolioView) -> None:
        """Trip the kill switch on breach. Call every bar."""
        if pf.peak_equity and (pf.peak_equity - pf.equity) / pf.peak_equity >= self.limits.max_drawdown:
            self.kill.trip(f"max drawdown {self.limits.max_drawdown:.0%} breached")
        if pf.equity <= 0:
            self.kill.trip("non-positive equity")

    def check(self, order: Order, pf: PortfolioView, snap: Snapshot, position_qty: float) -> Verdict:
        L = self.limits
        reduces = position_qty != 0 and order.qty * position_qty < 0 and abs(order.qty) <= abs(position_qty) + 1e-12
        if order.reduce_only and not reduces:
            return Verdict(False, 0.0, "reduce_only order would not reduce")
        if reduces:
            return Verdict(True, order.qty, "reduce allowed")  # exits always allowed

        # everything below is NEW risk
        if self.kill.tripped:
            return Verdict(False, 0.0, f"kill switch: {self.kill.reason()}")
        if self.code_risk_state(pf) != "safe":
            return Verdict(False, 0.0, f"risk_state={self.code_risk_state(pf)}")
        if snap.age_ms > L.stale_ms:
            return Verdict(False, 0.0, f"stale data {snap.age_ms}ms")
        if snap.spread_bps > L.max_spread_bps:
            return Verdict(False, 0.0, f"spread {snap.spread_bps:.1f}bps")
        if pf.equity <= 0:
            return Verdict(False, 0.0, "no equity")

        px = snap.mid
        qty = order.qty
        max_order = L.max_order_pct * pf.equity / px
        qty = max(-max_order, min(max_order, qty))
        max_pos = L.max_position_pct * pf.equity / px
        new_pos = max(-max_pos, min(max_pos, position_qty + qty))
        qty = new_pos - position_qty
        gross_room = max(0.0, L.max_gross_pct * pf.equity - pf.gross_notional) / px
        qty = max(-gross_room, min(gross_room, qty))
        if abs(qty) * px < 1e-9:
            return Verdict(False, 0.0, "no room under limits")
        return Verdict(True, qty, "ok" if qty == order.qty else "clipped to limits")
