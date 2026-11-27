"""Calibration + fractional Kelly.

Jev's direction confidence is a classifier score, NOT a win probability. We map it
to an empirical win rate (isotonic regression fitted on our own outcomes), then apply
Kelly with the measured payoff ratio net of costs, then the quarter-Kelly cap.
"""
from __future__ import annotations

import bisect
from dataclasses import dataclass, field


@dataclass
class IsotonicCalibrator:
    """Pool-adjacent-violators; monotone non-decreasing map score -> P(win)."""
    xs: list[float] = field(default_factory=list)
    ys: list[float] = field(default_factory=list)
    n: int = 0

    def fit(self, scores: list[float], wins: list[int]) -> "IsotonicCalibrator":
        pts = sorted(zip(scores, wins))
        blocks: list[list[float]] = []  # [sum_y, count, max_x]
        for x, y in pts:
            blocks.append([float(y), 1.0, x])
            while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] > blocks[-1][0] / blocks[-1][1]:
                s, c, mx = blocks.pop()
                blocks[-1][0] += s
                blocks[-1][1] += c
                blocks[-1][2] = mx
        self.xs = [b[2] for b in blocks]
        self.ys = [b[0] / b[1] for b in blocks]
        self.n = len(pts)
        return self

    @property
    def fitted(self) -> bool:
        return self.n > 0

    def predict(self, score: float) -> float:
        if not self.fitted:
            raise RuntimeError("calibrator not fitted")
        i = bisect.bisect_left(self.xs, score)
        return self.ys[min(i, len(self.ys) - 1)]

    def to_dict(self) -> dict:
        return {"xs": self.xs, "ys": self.ys, "n": self.n}

    @classmethod
    def from_dict(cls, d: dict) -> "IsotonicCalibrator":
        return cls(list(d["xs"]), list(d["ys"]), int(d["n"]))


def kelly_fraction(p: float, payoff_ratio: float) -> float:
    """Full Kelly for a binary bet: f* = p - (1-p)/b. Never negative."""
    if payoff_ratio <= 0:
        return 0.0
    return max(0.0, p - (1 - p) / payoff_ratio)


@dataclass(frozen=True)
class PayoffStats:
    """Measured from closed paper trades, NET of fees and slippage."""
    avg_win: float = 0.010
    avg_loss: float = 0.010

    @property
    def ratio(self) -> float:
        return self.avg_win / self.avg_loss if self.avg_loss > 0 else 0.0


def position_fraction(p_win: float, stats: PayoffStats, kelly_multiplier: float) -> float:
    return kelly_fraction(p_win, stats.ratio) * kelly_multiplier
