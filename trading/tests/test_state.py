import pytest
from agent.state import BookUpdate, CausalityError, StateEngine
from conftest import book, pf


def test_out_of_order_raises():
    e = StateEngine("X")
    e.on_book(book(t=2000))
    with pytest.raises(CausalityError):
        e.on_book(book(t=1000))


def test_snapshot_rejects_future_data():
    e = StateEngine("X")
    e.on_book(book(t=5000))
    with pytest.raises(CausalityError):
        e.snapshot(as_of=4000, pf=pf())


def test_rv_uses_only_completed_bars():
    e = StateEngine("X", bar_ms=1000)
    for i, m in enumerate([100, 101, 102, 103, 150]):
        e.on_book(book(t=i * 1000, bid=m - 0.01, ask=m + 0.01, lag=0))
    s = e.snapshot(as_of=4000, pf=pf())
    # bar ending 5000 (mid 150) is not complete at 4000 -> excluded from returns
    assert s.ret_1 == pytest.approx(__import__("math").log(103 / 102), rel=1e-6)


def test_crossed_book_rejected():
    with pytest.raises(ValueError):
        BookUpdate("X", 0, 0, ((100.0, 1.0),), ((99.0, 1.0),))


def test_prompt_under_budget_and_numeric():
    e = StateEngine("X")
    e.on_book(book(t=0))
    p = e.snapshot(100, pf(q=1, avg=100)).to_prompt()
    assert len(p) / 3 < 400
    assert "mid=" in p and "dd=" in p


def test_imbalance_and_drawdown_computed_in_code():
    e = StateEngine("X")
    e.on_book(book(t=0, bsz=9, asz=1))
    s = e.snapshot(100, pf(eq=8_500, peak=10_000))
    assert s.imbalance == pytest.approx(0.8)
    assert s.drawdown == pytest.approx(0.15)
