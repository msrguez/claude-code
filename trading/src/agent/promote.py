"""Promotion gate: walk-forward check, then explicit human approval.

Fits a candidate calibrator on the earlier 70% of labeled decisions (chronological) and
scores Brier on the later 30% against the ACTIVE calibrator (or raw confidence if there
is none). It writes config/active_calibration.json only if the candidate wins by a margin,
the holdout is large enough, AND --approve is passed.

Usage: python -m agent.promote --logs logs/ --active config/active_calibration.json [--approve]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .config import CostModel
from .review import brier, label, load_jsonl
from .sizing import IsotonicCalibrator


def walk_forward(labeled: list[dict], active: IsotonicCalibrator | None, split: float = 0.7):
    rows = sorted(labeled, key=lambda r: r["ts"])
    k = int(len(rows) * split)
    train, test = rows[:k], rows[k:]
    cand = IsotonicCalibrator().fit([r["decision"]["direction_conf"] for r in train], [r["win"] for r in train])
    tc = [r["decision"]["direction_conf"] for r in test]
    tw = [r["win"] for r in test]
    cur = [active.predict(c) for c in tc] if active and active.fitted else tc
    return cand, brier([cand.predict(c) for c in tc], tw), brier(cur, tw), len(test)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--logs", default="logs")
    ap.add_argument("--active", default="config/active_calibration.json")
    ap.add_argument("--horizon", type=int, default=15)
    ap.add_argument("--min-holdout", type=int, default=300)
    ap.add_argument("--margin", type=float, default=0.002)
    ap.add_argument("--approve", action="store_true")
    a = ap.parse_args(argv)

    lab = label(load_jsonl(Path(a.logs) / "decisions.jsonl"), a.horizon, CostModel().round_trip_bps)
    ap_path = Path(a.active)
    active = IsotonicCalibrator.from_dict(json.loads(ap_path.read_text())) if ap_path.exists() else None
    cand, b_new, b_cur, n = walk_forward(lab, active)
    print(json.dumps({"holdout_n": n, "brier_candidate": b_new, "brier_active": b_cur}, indent=2))
    if n < a.min_holdout:
        print(f"REJECT: holdout {n} < {a.min_holdout}")
        return 1
    if not b_new < b_cur - a.margin:
        print("REJECT: candidate does not beat active by margin")
        return 1
    if not a.approve:
        print("PASS walk-forward. Re-run with --approve to apply (human decision).")
        return 2
    ap_path.parent.mkdir(parents=True, exist_ok=True)
    ap_path.write_text(json.dumps(cand.to_dict()))
    print(f"PROMOTED -> {ap_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
