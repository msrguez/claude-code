from agent.config import RiskLimits
from agent.risk import KillSwitch, Order, RiskLayer
from agent.state import StateEngine
from conftest import book, pf
import pytest


def snap(t=0, as_of=100, **kw):
    e = StateEngine("X")
    e.on_book(book(t=t, **kw))
    return e.snapshot(as_of, pf())


@pytest.fixture
def risk(tmp_path):
    return RiskLayer(RiskLimits(), KillSwitch(tmp_path / "KILL"))


def test_limits_cannot_be_loosened():
    with pytest.raises(AssertionError):
        RiskLimits(max_drawdown=0.30)
    with pytest.raises(AssertionError):
        RiskLimits(kelly_multiplier=0.5)
    with pytest.raises(Exception):
        RiskLimits().max_drawdown = 0.5  # frozen


def test_kill_switch_blocks_new_risk_but_allows_exit(risk):
    risk.kill.trip("drill")
    assert not risk.check(Order("X", 1, False, "t"), pf(), snap(), 0).allowed
    assert risk.check(Order("X", -1, True, "exit"), pf(q=1, avg=100), snap(), 1).allowed


def test_kill_switch_persists_across_instances(tmp_path):
    KillSwitch(tmp_path / "K").trip("x")
    assert RiskLayer(RiskLimits(), KillSwitch(tmp_path / "K")).kill.tripped


def test_drawdown_trips_kill(risk):
    risk.update(pf(eq=8_500, peak=10_000))
    assert risk.kill.tripped


def test_daily_loss_blocks_entries(risk):
    p = pf(eq=9_690, peak=10_000, day=10_000)
    assert risk.code_risk_state(p) == "reduce"
    assert not risk.check(Order("X", 1, False, "t"), p, snap(), 0).allowed


def test_position_and_order_caps_clip(risk):
    v = risk.check(Order("X", 1_000, False, "huge"), pf(), snap(), 0)
    assert v.allowed and v.qty * 100 <= 0.05 * 10_000 + 1e-6


def test_stale_and_wide_spread_block(risk):
    assert not risk.check(Order("X", 1, False, "t"), pf(), snap(as_of=10_000), 0).allowed
    assert not risk.check(Order("X", 1, False, "t"), pf(), snap(bid=99.0, ask=101.0), 0).allowed


def test_reduce_only_cannot_add(risk):
    assert not risk.check(Order("X", 1, True, "t"), pf(q=1, avg=100), snap(), 1).allowed
