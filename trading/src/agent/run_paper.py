"""Paper runner. Replays recorded book updates (JSONL) or a synthetic feed. There is no live-order path.

python -m agent.run_paper --theses config/theses.json --replay data/books.jsonl --logs logs/
python -m agent.run_paper --theses config/theses.json --synthetic 20000 --logs logs/

Replay line format: {"symbol","ts_exchange","ts_received","bids":[[p,s],...],"asks":[[p,s],...]}
Record it with any exchange websocket client (not in this container: exchange hosts are
blocked by the sandbox network policy). Use StubJev until HttpJevClient's wire format is verified.
"""
from __future__ import annotations

import argparse
import heapq
import json
from pathlib import Path

from .jev_client import HttpJevClient, StubJev
from .loop import Agent, run, synthetic_feed
from .schema import Thesis
from .sizing import IsotonicCalibrator
from .state import BookUpdate


def load_theses(p: Path) -> list[Thesis]:
    return [Thesis(**{k: v for k, v in t.items() if k in Thesis.__dataclass_fields__})
            for t in json.loads(p.read_text())["theses"]]


def replay(p: Path):
    with p.open() as f:
        for line in f:
            d = json.loads(line)
            yield BookUpdate(d["symbol"], d["ts_exchange"], d["ts_received"],
                             tuple(map(tuple, d["bids"])), tuple(map(tuple, d["asks"])))


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--theses", default="config/theses.json")
    ap.add_argument("--replay")
    ap.add_argument("--synthetic", type=int)
    ap.add_argument("--logs", default="logs")
    ap.add_argument("--jev", choices=["stub", "http"], default="stub")
    ap.add_argument("--calibration", default="config/active_calibration.json")
    a = ap.parse_args(argv)
    theses = [t for t in load_theses(Path(a.theses)) if t.allowed_direction != "neutral"]
    cal_p = Path(a.calibration)
    cal = IsotonicCalibrator.from_dict(json.loads(cal_p.read_text())) if cal_p.exists() else None
    ag = Agent(theses, StubJev() if a.jev == "stub" else HttpJevClient(), a.logs, calibrator=cal)
    if a.replay:
        feed = replay(Path(a.replay))
    else:
        t0 = 1_795_000_000_000
        feed = heapq.merge(*[synthetic_feed(t.symbol, t0 + i, a.synthetic or 5000, seed=i)
                             for i, t in enumerate(theses)], key=lambda u: u.ts_received)
    run(ag, feed)
    print(json.dumps({"equity": round(ag.broker.equity(), 2), "fills": len(ag.broker.fills),
                      "kill_switch": ag.risk.kill.tripped}))


if __name__ == "__main__":
    main()
