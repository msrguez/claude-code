"""Deterministic, causal state engine.

Every field is computed in code from data whose ts_received <= as_of. The model
sees only Snapshot.to_prompt(). Mid, spread, imbalance, realized vol, inventory
and drawdown are computed here, never by the model.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field


class CausalityError(RuntimeError):
    pass


@dataclass(frozen=True)
class BookUpdate:
    symbol: str
    ts_exchange: int          # ms, exchange timestamp
    ts_received: int          # ms, when *we* had it — this is what causality uses
    bids: tuple[tuple[float, float], ...]   # (price, size), best first
    asks: tuple[tuple[float, float], ...]

    def __post_init__(self) -> None:
        if not self.bids or not self.asks:
            raise ValueError("empty book side")
        if self.bids[0][0] >= self.asks[0][0]:
            raise ValueError("crossed or locked book")
        if self.ts_received < self.ts_exchange:
            raise CausalityError("received before exchange timestamp")


@dataclass(frozen=True)
class PortfolioView:
    position_qty: float
    avg_entry: float
    equity: float
    peak_equity: float
    day_start_equity: float
    gross_notional: float


@dataclass(frozen=True)
class Snapshot:
    symbol: str
    as_of: int
    data_ts: int              # ts_received of the newest update used
    mid: float
    spread_bps: float
    imbalance: float          # top-5 depth: (bid-ask)/(bid+ask) in [-1, 1]
    ret_1: float              # last completed bar log return
    ret_n: float              # log return over the rv window
    rv_ann: float             # annualized realized vol from completed bars
    inventory_pct: float      # signed position notional / equity
    unrealized_pct: float     # unrealized pnl / equity
    drawdown: float           # (peak - equity) / peak
    daily_pnl_pct: float
    bars_used: int

    @property
    def age_ms(self) -> int:
        return self.as_of - self.data_ts

    def to_prompt(self) -> str:
        s = (
            f"sym={self.symbol} t={self.as_of} mid={self.mid:.6g} spr_bps={self.spread_bps:.2f} "
            f"imb={self.imbalance:+.3f} r1={self.ret_1:+.5f} rN={self.ret_n:+.5f} "
            f"rv={self.rv_ann:.3f} inv={self.inventory_pct:+.4f} upnl={self.unrealized_pct:+.4f} "
            f"dd={self.drawdown:.4f} dpnl={self.daily_pnl_pct:+.4f} n={self.bars_used}"
        )
        # Conservative token bound: ~1 token per 3 chars for numeric text.
        assert len(s) / 3 < 400, "snapshot exceeds 400-token budget"
        return s


@dataclass
class StateEngine:
    symbol: str
    bar_ms: int = 60_000
    rv_window: int = 60
    depth_levels: int = 5
    _last: BookUpdate | None = None
    _bar_closes: deque = field(default_factory=lambda: deque(maxlen=2000))  # (bar_end_ts, mid)
    _cur_bar_end: int | None = None
    _cur_mid: float | None = None

    def on_book(self, u: BookUpdate) -> None:
        if u.symbol != self.symbol:
            raise ValueError("wrong symbol")
        if self._last is not None and u.ts_received < self._last.ts_received:
            raise CausalityError("out-of-order update")
        mid = (u.bids[0][0] + u.asks[0][0]) / 2
        bar_end = (u.ts_received // self.bar_ms + 1) * self.bar_ms
        if self._cur_bar_end is not None and bar_end > self._cur_bar_end:
            # previous bar completed; its close is the last mid seen inside it
            self._bar_closes.append((self._cur_bar_end, self._cur_mid))
        self._cur_bar_end, self._cur_mid = bar_end, mid
        self._last = u

    def snapshot(self, as_of: int, pf: PortfolioView) -> Snapshot:
        u = self._last
        if u is None:
            raise CausalityError("no data")
        if u.ts_received > as_of:
            raise CausalityError("latest update is from the future relative to as_of")
        bb, ba = u.bids[0][0], u.asks[0][0]
        mid = (bb + ba) / 2
        bd = sum(s for _, s in u.bids[: self.depth_levels])
        ad = sum(s for _, s in u.asks[: self.depth_levels])
        imb = (bd - ad) / (bd + ad) if bd + ad > 0 else 0.0

        closes = [m for end, m in self._bar_closes if end <= as_of][-(self.rv_window + 1):]
        rets = [math.log(b / a) for a, b in zip(closes, closes[1:])]
        if len(rets) >= 2:
            mu = sum(rets) / len(rets)
            var = sum((r - mu) ** 2 for r in rets) / (len(rets) - 1)
            rv = math.sqrt(var) * math.sqrt(365 * 24 * 3600 * 1000 / self.bar_ms)
        else:
            rv = 0.0

        notional = pf.position_qty * mid
        eq = pf.equity if pf.equity > 0 else 1e-12
        upnl = pf.position_qty * (mid - pf.avg_entry) if pf.position_qty else 0.0
        return Snapshot(
            symbol=self.symbol, as_of=as_of, data_ts=u.ts_received, mid=mid,
            spread_bps=(ba - bb) / mid * 1e4, imbalance=imb,
            ret_1=rets[-1] if rets else 0.0, ret_n=sum(rets),
            rv_ann=rv, inventory_pct=notional / eq, unrealized_pct=upnl / eq,
            drawdown=max(0.0, (pf.peak_equity - pf.equity) / pf.peak_equity) if pf.peak_equity else 0.0,
            daily_pnl_pct=(pf.equity - pf.day_start_equity) / pf.day_start_equity if pf.day_start_equity else 0.0,
            bars_used=len(rets),
        )
