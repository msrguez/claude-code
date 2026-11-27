import heapq
import json
import pytest
from agent.jev_client import StubJev
from agent.loop import Agent, run, synthetic_feed
from agent.review import brier, review
from agent.config import CostModel
from agent.schema import Thesis

T0 = 1_795_000_000_000  # ms


def theses():
    return [Thesis("AAA", "long", "t", "x", "2099-01-01"), Thesis("BBB", "short", "t", "x", "2099-01-01")]


def feed(n=4000, seed=1, perturb_after=None):
    a = list(synthetic_feed("AAA", T0, n, seed=seed))
    b = list(synthetic_feed("BBB", T0 + 3, n, seed=seed + 1, px0=50))
    if perturb_after is not None:
        a = [u if u.ts_received <= perturb_after else
             type(u)(u.symbol, u.ts_exchange, u.ts_received,
                     tuple((p * 1.2, s) for p, s in u.bids), tuple((p * 1.2, s) for p, s in u.asks))
             for u in a]
    return heapq.merge(a, b, key=lambda u: u.ts_received)


def test_runs_and_accounting_consistent(tmp_path):
    ag = Agent(theses(), StubJev(), tmp_path)
    run(ag, feed())
    br = ag.broker
    eq = br.cash + sum(q * br.mid(s) for s, (q, _, _) in br.pos.items())
    assert eq == pytest.approx(br.equity())
    dec = [json.loads(l) for l in (tmp_path / "decisions.jsonl").read_text().splitlines()]
    assert len(dec) > 100
    assert br.fills and all(f.fee > 0 for f in br.fills)
    # no position ever exceeded the per-symbol cap at fill time (+ tolerance for price moves)
    for o in (json.loads(l) for l in (tmp_path / "orders.jsonl").read_text().splitlines()):
        if o["allowed"] and "exit" not in o["reason"]:
            assert abs(o["qty"]) * 200 < 0.05 * 10_000 * 2.5


def test_no_lookahead(tmp_path):
    cut = T0 + 2000 * 1000
    a1 = Agent(theses(), StubJev(), tmp_path / "a")
    run(a1, feed())
    a2 = Agent(theses(), StubJev(), tmp_path / "b")
    run(a2, feed(perturb_after=cut))
    load = lambda p: [json.loads(l) for l in (p / "decisions.jsonl").read_text().splitlines()]
    d1 = [d for d in load(tmp_path / "a") if d["ts"] <= cut]
    d2 = [d for d in load(tmp_path / "b") if d["ts"] <= cut]
    assert d1 == d2 and len(d1) > 10


def test_kill_switch_flattens_on_next_bar(tmp_path):
    ag = Agent(theses(), StubJev(), tmp_path)
    run(ag, feed(n=1500))
    ag.risk.kill.trip("drill")
    for s in list(ag.broker.pos):
        ag.broker.pos[s] = [1.0, ag.broker.mid(s), 0.0]
    ag.on_bar(T0 + 1600 * 1000)
    assert all(q == 0 for q, _, _ in ag.broker.pos.values())


def test_review_produces_proposal_without_applying(tmp_path):
    ag = Agent(theses(), StubJev(), tmp_path)
    run(ag, feed())
    rep = review(tmp_path, 5, CostModel())
    assert rep["n_labeled"] > 0 and rep["status"].startswith("PROPOSAL")
    assert not (tmp_path / "active_calibration.json").exists()


def test_brier_known_values():
    assert brier([1.0, 0.0], [1, 0]) == 0
    assert brier([0.5, 0.5], [1, 0]) == 0.25
