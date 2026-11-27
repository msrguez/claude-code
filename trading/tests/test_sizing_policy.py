import pytest
from agent.config import GateConfig, RiskLimits
from agent.policy import decide, effective_risk_state
from agent.schema import Decision, Thesis, parse_decision
from agent.sizing import IsotonicCalibrator, PayoffStats, kelly_fraction, position_fraction

TH = Thesis("X", "long", "test", "price < 90", "2099-01-01")
G, L = GateConfig(), RiskLimits()


def dec(**kw):
    base = dict(regime="trending", regime_conf=0.8, direction="long", direction_conf=0.9,
                toxic_flow=False, setup_quality=3, risk_state="safe")
    base.update(kw)
    return Decision(**base)


def act(d, rs="safe", q=0.0, cal=None, stats=PayoffStats()):
    return decide(d, TH, rs, q, cal, stats, G, L, "2026-11-27")


def test_kelly():
    assert kelly_fraction(0.6, 1.0) == pytest.approx(0.2)
    assert kelly_fraction(0.4, 1.0) == 0.0
    assert position_fraction(0.6, PayoffStats(0.01, 0.01), 0.25) == pytest.approx(0.05)


def test_isotonic_monotone():
    c = IsotonicCalibrator().fit([0.9, 0.1, 0.5, 0.7, 0.3, 0.8], [1, 0, 1, 0, 0, 1])
    ys = [c.predict(x) for x in (0.0, 0.3, 0.5, 0.7, 0.9, 1.0)]
    assert ys == sorted(ys)


def test_gate_passes_probe_when_uncalibrated():
    a = act(dec())
    assert a.kind == "enter" and a.fraction == G.probe_fraction and a.side == 1


@pytest.mark.parametrize("kw,why", [
    (dict(setup_quality=1), "setup_quality"), (dict(direction_conf=0.80), "conf"),
    (dict(toxic_flow=True), "toxic"), (dict(direction="short"), "direction"),
    (dict(risk_state="near_limit"), "risk_state"),
])
def test_gate_blocks(kw, why):
    a = act(dec(**kw))
    assert a.kind == "hold" and why in a.reason


def test_model_cannot_loosen_code_risk_state():
    assert effective_risk_state("reduce", "safe") == "reduce"
    assert act(dec(risk_state="safe"), rs="near_limit").kind == "hold"


def test_crisis_flattens_then_escalates():
    a = act(dec(regime="crisis"), q=1.0)
    assert a.kind == "exit" and a.escalate


def test_low_conf_escalates():
    assert act(dec(direction_conf=0.55)).escalate


def test_calibrated_no_edge_holds():
    cal = IsotonicCalibrator().fit([0.5 + i / 1000 for i in range(400)], [1 - i % 2 for i in range(400)])
    a = act(dec(), cal=cal)
    assert a.kind == "hold" and "no edge" in a.reason


def test_malformed_jev_output_fails_closed():
    assert parse_decision({"regime": {"value": "moon"}}) is None
    assert parse_decision(None) is None
    assert act(None).kind == "hold"
