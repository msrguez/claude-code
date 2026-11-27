"""Nightly review. Reads the session logs and writes a PROPOSAL. It never changes live config.

Usage: python -m agent.review --logs logs/ --out review/proposals --horizon 15

Caveat: with horizon > 1, consecutive labels overlap and are autocorrelated, so the
effective sample size is much smaller than the row count. Treat a single night as noise.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from .config import CostModel
from .sizing import IsotonicCalibrator


def load_jsonl(p: Path) -> list[dict]:
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]


def brier(probs: list[float], outcomes: list[int]) -> float:
    if not probs:
        return float("nan")
    return sum((p - o) ** 2 for p, o in zip(probs, outcomes)) / len(probs)


def label(decisions: list[dict], horizon: int, cost_bps: float) -> list[dict]:
    """Attach forward outcome to each directional decision: win iff side*fwd_logret > cost."""
    by_sym = defaultdict(list)
    for d in decisions:
        by_sym[d["sym"]].append(d)
    out = []
    for rows in by_sym.values():
        rows.sort(key=lambda r: r["ts"])
        for i, r in enumerate(rows):
            dec = r.get("decision")
            if not dec or dec["direction"] == "neutral" or i + horizon >= len(rows):
                continue
            side = 1 if dec["direction"] == "long" else -1
            fwd = math.log(rows[i + horizon]["mid"] / r["mid"])
            net = side * fwd - cost_bps / 1e4
            out.append({**r, "fwd": fwd, "net": net, "win": int(net > 0)})
    return out


def reliability(probs, wins, bins=10):
    b = defaultdict(lambda: [0, 0.0, 0])
    for p, w in zip(probs, wins):
        k = min(int(p * bins), bins - 1)
        b[k][0] += 1
        b[k][1] += p
        b[k][2] += w
    return [{"bin": k / bins, "n": n, "mean_p": sp / n, "hit": sw / n} for k, (n, sp, sw) in sorted(b.items())]


def review(log_dir: Path, horizon: int, costs: CostModel) -> dict:
    decisions = load_jsonl(log_dir / "decisions.jsonl")
    fills = load_jsonl(log_dir / "fills.jsonl")
    orders = load_jsonl(log_dir / "orders.jsonl")
    lab = label(decisions, horizon, costs.round_trip_bps)

    probs = [r["decision"]["direction_conf"] for r in lab]
    wins = [r["win"] for r in lab]
    base = sum(wins) / len(wins) if wins else float("nan")

    entered = [r for r in lab if r["action"]["kind"] == "enter"]
    blocked = [r for r in lab if r["action"]["kind"] == "hold" and r["action"]["reason"].startswith("gate:")]
    miss_reasons = Counter()
    for r in blocked:
        if r["win"]:
            for part in r["action"]["reason"][5:].split(";"):
                miss_reasons[part.strip().split(" ")[0]] += 1

    sweep = []
    for th in [0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95]:
        sel = [r for r in lab if r["decision"]["direction_conf"] > th and r["decision"]["setup_quality"] >= 2]
        if sel:
            sweep.append({"min_conf": th, "n": len(sel), "hit": sum(r["win"] for r in sel) / len(sel),
                          "mean_net_bps": 1e4 * sum(r["net"] for r in sel) / len(sel)})

    closed = [f["closed_return"] for f in fills if f.get("closed_return") is not None]
    wins_r = [c for c in closed if c > 0]
    loss_r = [-c for c in closed if c <= 0]

    cal = IsotonicCalibrator().fit(probs, wins) if len(probs) >= 50 else None
    return {
        "generated": dt.datetime.now(dt.timezone.utc).isoformat(),
        "horizon_bars": horizon,
        "n_decisions": len(decisions), "n_labeled": len(lab),
        "n_entries": len(entered), "n_fills": len(fills),
        "n_risk_rejections": sum(1 for o in orders if not o["allowed"]),
        "risk_rejection_reasons": dict(Counter(o["risk"].split(" ")[0] for o in orders if not o["allowed"])),
        "brier_raw_conf": brier(probs, wins),
        "brier_base_rate": base * (1 - base) if wins else float("nan"),
        "base_win_rate": base,
        "brier_entries": brier([r["decision"]["direction_conf"] for r in entered], [r["win"] for r in entered]),
        "reliability": reliability(probs, wins),
        "misses_by_block_reason": dict(miss_reasons),
        "threshold_sweep": sweep,
        "closed_trades": len(closed),
        "payoff_proposal": {"avg_win": sum(wins_r) / len(wins_r) if wins_r else None,
                            "avg_loss": sum(loss_r) / len(loss_r) if loss_r else None},
        "calibrator_proposal": cal.to_dict() if cal else None,
        "status": "PROPOSAL - not applied. Use promote.py with --approve after walk-forward check.",
    }


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--logs", default="logs")
    ap.add_argument("--out", default="review/proposals")
    ap.add_argument("--horizon", type=int, default=15)
    a = ap.parse_args(argv)
    rep = review(Path(a.logs), a.horizon, CostModel())
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    stamp = dt.date.today().isoformat()
    (out / f"{stamp}.json").write_text(json.dumps(rep, indent=2))
    print(json.dumps({k: rep[k] for k in ("n_labeled", "brier_raw_conf", "brier_base_rate",
                                          "n_entries", "closed_trades")}, indent=2))


if __name__ == "__main__":
    main()
