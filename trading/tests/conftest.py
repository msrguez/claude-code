import pytest
from agent.state import BookUpdate, PortfolioView, StateEngine


def book(sym="X", t=0, bid=99.99, ask=100.01, bsz=5.0, asz=5.0, lag=10):
    return BookUpdate(sym, t, t + lag, ((bid, bsz),), ((ask, asz),))


def pf(q=0.0, avg=0.0, eq=10_000.0, peak=10_000.0, day=10_000.0, gross=0.0):
    return PortfolioView(q, avg, eq, peak, day, gross)


@pytest.fixture
def mkbook():
    return book


@pytest.fixture
def mkpf():
    return pf
