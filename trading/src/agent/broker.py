"""Paper broker. Taker fills at the touch plus slippage plus fee. There is no live path."""
from __future__ import annotations

from dataclasses import dataclass, field

from .config import CostModel
from .state import BookUpdate, PortfolioView


@dataclass(frozen=True)
class Fill:
    ts: int
    symbol: str
    qty: float
    price: float
    fee: float
    realized: float
    closed_return: float | None   # net return on entry notional when a trade fully closes


@dataclass
class PaperBroker:
    starting_equity: float
    costs: CostModel = field(default_factory=CostModel)
    cash: float = 0.0
    pos: dict = field(default_factory=dict)        # sym -> [qty, avg_entry, entry_fees]
    books: dict = field(default_factory=dict)      # sym -> BookUpdate
    peak_equity: float = 0.0
    day_start_equity: float = 0.0
    day: int | None = None
    fills: list = field(default_factory=list)

    def __post_init__(self) -> None:
        self.cash = self.starting_equity
        self.peak_equity = self.day_start_equity = self.starting_equity

    def mark(self, u: BookUpdate) -> None:
        self.books[u.symbol] = u

    def mid(self, sym: str) -> float:
        b = self.books[sym]
        return (b.bids[0][0] + b.asks[0][0]) / 2

    def equity(self) -> float:
        return self.cash + sum(q * self.mid(s) for s, (q, _, _) in self.pos.items() if q)

    def gross(self) -> float:
        return sum(abs(q * self.mid(s)) for s, (q, _, _) in self.pos.items() if q)

    def roll(self, ts_ms: int) -> None:
        eq = self.equity()
        d = ts_ms // 86_400_000
        if self.day is None or d != self.day:
            self.day, self.day_start_equity = d, eq
        self.peak_equity = max(self.peak_equity, eq)

    def qty(self, sym: str) -> float:
        return self.pos.get(sym, [0.0, 0.0, 0.0])[0]

    def view(self, sym: str) -> PortfolioView:
        q, avg, _ = self.pos.get(sym, [0.0, 0.0, 0.0])
        return PortfolioView(q, avg, self.equity(), self.peak_equity, self.day_start_equity, self.gross())

    def execute(self, sym: str, qty: float, ts: int) -> Fill:
        b = self.books[sym]
        slip = self.costs.slippage_bps / 1e4
        px = b.asks[0][0] * (1 + slip) if qty > 0 else b.bids[0][0] * (1 - slip)
        fee = abs(qty) * px * self.costs.taker_fee_bps / 1e4
        self.cash -= qty * px + fee
        q, avg, efees = self.pos.get(sym, [0.0, 0.0, 0.0])
        realized, closed_ret = 0.0, None
        if q == 0 or q * qty > 0:                      # open or add
            nq = q + qty
            avg = (q * avg + qty * px) / nq
            efees += fee
        else:                                          # reduce / close / flip
            closing = min(abs(qty), abs(q)) * (1 if q > 0 else -1)
            realized = closing * (px - avg)
            frac_closed = abs(closing) / abs(q)
            alloc_fees = efees * frac_closed
            if abs(qty) >= abs(q) - 1e-12:
                closed_ret = (realized - alloc_fees - fee * abs(closing) / abs(qty)) / (abs(closing) * avg)
            efees -= alloc_fees
            nq = q + qty
            if abs(nq) < 1e-12:
                nq, avg, efees = 0.0, 0.0, 0.0
            elif nq * q < 0:                           # flipped
                avg, efees = px, fee * abs(nq) / abs(qty)
        self.pos[sym] = [nq, avg, efees]
        f = Fill(ts, sym, qty, px, fee, realized, closed_ret)
        self.fills.append(f)
        return f
