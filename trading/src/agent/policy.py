"""Gate + escalation. Jev judges; this code decides. Jev's risk_state can only tighten."""
from __future__ import annotations

from dataclasses import dataclass

from .config import GateConfig, RiskLimits
from .schema import Decision, Thesis
from .sizing import IsotonicCalibrator, PayoffStats, position_fraction

_RS_ORDER = {"safe": 0, "near_limit": 1, "reduce": 2}


@dataclass(frozen=True)
class Action:
    kind: str            # enter | exit | hold
    side: int            # +1 long, -1 short, 0
    fraction: float      # of equity (pre risk-layer clipping)
    p_win: float | None
    reason: str
    escalate: bool = False
    escalate_reason: str = ""


def effective_risk_state(code_rs: str, model_rs: str | None) -> str:
    if model_rs is None:
        return code_rs
    return max(code_rs, model_rs, key=_RS_ORDER.__getitem__)


def decide(dec: Decision | None, thesis: Thesis, code_rs: str, position_qty: float,
           calibrator: IsotonicCalibrator | None, stats: PayoffStats,
           gate: GateConfig, limits: RiskLimits, today_iso: str) -> Action:
    side_now = (position_qty > 0) - (position_qty < 0)

    if dec is None:
        return Action("hold", 0, 0.0, None, "no valid decision (fail closed)")

    esc, esc_r = False, ""
    if dec.regime == "crisis":
        esc, esc_r = True, "regime=crisis"
    elif dec.direction_conf < gate.escalate_below_conf:
        esc, esc_r = True, f"direction_conf {dec.direction_conf:.2f} < {gate.escalate_below_conf}"

    # deterministic de-risking FIRST, escalation second
    if side_now and dec.regime == "crisis":
        return Action("exit", -side_now, 0.0, None, "crisis: flatten", esc, esc_r)
    if side_now and today_iso > thesis.expires:
        return Action("exit", -side_now, 0.0, None, "thesis expired", esc, esc_r)
    rs = effective_risk_state(code_rs, dec.risk_state)
    if side_now and rs == "reduce":
        return Action("exit", -side_now, 0.0, None, "risk_state=reduce", esc, esc_r)
    if side_now:
        want = {"long": 1, "short": -1}.get(dec.direction, 0)
        if want == -side_now and dec.direction_conf > gate.min_direction_conf:
            return Action("exit", -side_now, 0.0, None, "confident reversal", esc, esc_r)
        return Action("hold", 0, 0.0, None, "holding", esc, esc_r)

    # ---- flat: entry gate ----
    blocks = []
    if today_iso > thesis.expires:
        blocks.append("thesis expired")
    if dec.setup_quality < gate.min_setup_quality:
        blocks.append(f"setup_quality {dec.setup_quality}")
    if not dec.direction_conf > gate.min_direction_conf:
        blocks.append(f"conf {dec.direction_conf:.2f}")
    if rs != "safe":
        blocks.append(f"risk_state {rs}")
    if dec.toxic_flow:
        blocks.append("toxic_flow")
    if dec.regime == "crisis":
        blocks.append("crisis")
    if dec.direction == "neutral" or dec.direction != thesis.allowed_direction:
        blocks.append(f"direction {dec.direction} vs thesis {thesis.allowed_direction}")
    if blocks:
        return Action("hold", 0, 0.0, None, "gate: " + "; ".join(blocks), esc, esc_r)

    side = 1 if dec.direction == "long" else -1
    if calibrator is not None and calibrator.n >= gate.min_calibration_samples:
        p = calibrator.predict(dec.direction_conf)
        frac = position_fraction(p, stats, limits.kelly_multiplier)
        if frac <= 0:
            return Action("hold", 0, 0.0, p, f"no edge after calibration (p={p:.3f})", esc, esc_r)
        return Action("enter", side, frac, p, "gated entry (calibrated kelly)", esc, esc_r)
    return Action("enter", side, gate.probe_fraction, None, "gated entry (probe size; uncalibrated)", esc, esc_r)
