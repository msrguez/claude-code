"""Jev decision schema: compiled per thesis, parsed and validated strictly.

Anything malformed parses to None, and the policy treats None as HOLD (fail closed).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

SCHEMA_VERSION = "1.0.0"

REGIMES = ("trending", "mean_reverting", "high_vol", "crisis")
DIRECTIONS = ("long", "short", "neutral")
RISK_STATES = ("safe", "near_limit", "reduce")

FIELDS: dict[str, dict[str, Any]] = {
    "regime": {"type": "choice", "options": list(REGIMES),
               "question": "Which market regime best describes this state?"},
    "direction": {"type": "choice", "options": list(DIRECTIONS),
                  "question": "Over the next few bars, which direction has the edge, given the thesis?"},
    "toxic_flow": {"type": "bool",
                   "question": "Does the order flow look informed/toxic (adverse selection likely)?"},
    "setup_quality": {"type": "score", "min": 0, "max": 3,
                      "question": "How clean is the entry setup relative to the thesis (0=none, 3=ideal)?"},
    "risk_state": {"type": "choice", "options": list(RISK_STATES),
                   "question": "Given inventory, drawdown and volatility, what is the risk posture?"},
}


@dataclass(frozen=True)
class Thesis:
    symbol: str
    allowed_direction: str        # long | short | neutral (neutral = no new entries)
    summary: str
    invalidation: str
    expires: str                  # ISO date; after this the thesis is dead
    schema_version: str = SCHEMA_VERSION

    def __post_init__(self) -> None:
        assert self.allowed_direction in DIRECTIONS


def compile_schema(thesis: Thesis) -> dict[str, Any]:
    """Build the typed request for one finalist. All finalists go in one batched call."""
    return {
        "id": f"{thesis.symbol}@{thesis.schema_version}",
        "context": (f"Thesis ({thesis.allowed_direction}) for {thesis.symbol}: {thesis.summary} "
                    f"Invalidated if: {thesis.invalidation}"),
        "fields": FIELDS,
    }


@dataclass(frozen=True)
class Decision:
    regime: str
    regime_conf: float
    direction: str
    direction_conf: float
    toxic_flow: bool
    setup_quality: int
    risk_state: str
    raw_version: str = ""


def _conf(x: Any) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if 0.0 <= v <= 1.0 else None


def parse_decision(raw: dict[str, Any] | None) -> Decision | None:
    """Expected normalized form (adapter's job to produce it):
    {"regime": {"value": str, "confidence": float}, "direction": {...},
     "toxic_flow": {"value": bool}, "setup_quality": {"value": int}, "risk_state": {"value": str}}
    """
    if not isinstance(raw, dict):
        return None
    try:
        reg, rc = raw["regime"]["value"], _conf(raw["regime"].get("confidence"))
        d, dc = raw["direction"]["value"], _conf(raw["direction"].get("confidence"))
        tox = raw["toxic_flow"]["value"]
        sq = raw["setup_quality"]["value"]
        rs = raw["risk_state"]["value"]
    except (KeyError, TypeError, AttributeError):
        return None
    if reg not in REGIMES or d not in DIRECTIONS or rs not in RISK_STATES:
        return None
    if not isinstance(tox, bool) or isinstance(sq, bool) or not isinstance(sq, int) or not 0 <= sq <= 3:
        return None
    if rc is None or dc is None:
        return None
    return Decision(reg, rc, d, dc, tox, sq, rs, str(raw.get("version", "")))
