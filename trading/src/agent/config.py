"""Hard limits. Frozen: nothing at runtime, and certainly no model, can mutate them."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RiskLimits:
    max_drawdown: float = 0.15            # from equity peak -> kill switch
    max_daily_loss: float = 0.03          # of start-of-day equity -> no new risk today
    max_position_pct: float = 0.10        # per-symbol notional / equity
    max_gross_pct: float = 0.30           # sum |notional| / equity
    max_order_pct: float = 0.05           # single order notional / equity
    stop_loss_pct: float = 0.04           # adverse move from entry -> forced exit
    kelly_multiplier: float = 0.25        # hard cap: quarter Kelly
    stale_ms: int = 5_000
    max_spread_bps: float = 15.0
    near_limit_frac: float = 0.6          # >=60% of any limit used -> near_limit

    def __post_init__(self) -> None:
        assert 0 < self.max_drawdown <= 0.15, "max drawdown may not exceed 15%"
        assert 0 < self.kelly_multiplier <= 0.25, "Kelly multiplier capped at 0.25"


@dataclass(frozen=True)
class GateConfig:
    min_setup_quality: int = 2
    min_direction_conf: float = 0.80      # strict >
    escalate_below_conf: float = 0.60
    probe_fraction: float = 0.002         # size used before calibrator has enough data
    min_calibration_samples: int = 200


@dataclass(frozen=True)
class CostModel:
    taker_fee_bps: float = 5.0            # per side; set to your venue's actual tier
    slippage_bps: float = 2.0             # beyond touch, per side

    @property
    def round_trip_bps(self) -> float:
        return 2 * (self.taker_fee_bps + self.slippage_bps)
