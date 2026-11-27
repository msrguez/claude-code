"""Jev client. The policy depends only on the JevClient protocol.

HttpJevClient's WIRE FORMAT IS UNVERIFIED. Secondary sources (Sept-Nov 2026) describe
POST api.typesafe.ai/v1/systemone with model "jev-1.13.0" (pin it; don't use
jev-latest). Check the request/response shape against TypeSafe's own docs, then fix
_to_request/_normalize. Until then, run with StubJev.
"""
from __future__ import annotations

import json
import os
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Protocol


class JevClient(Protocol):
    def evaluate_many(self, state: dict[str, str], schemas: list[dict[str, Any]]) -> dict[str, dict | None]:
        """state: symbol -> snapshot prompt. Returns schema id -> normalized raw decision (or None)."""
        ...


class StubJev:
    """Deterministic heuristic stand-in for wiring, tests and paper dry runs.
    It is not a strategy. Its confidences are NOT calibrated."""

    def evaluate_many(self, state, schemas):
        out = {}
        for sch in schemas:
            sym = sch["id"].split("@")[0]
            kv = dict(p.split("=", 1) for p in state[sym].split())
            imb, rn, rv = float(kv["imb"]), float(kv["rN"]), float(kv["rv"])
            dd = float(kv["dd"])
            regime = "crisis" if rv > 2.0 else "high_vol" if rv > 1.0 else ("trending" if abs(rn) > 0.01 else "mean_reverting")
            score = 0.6 * imb + 40 * rn
            direction = "long" if score > 0.05 else "short" if score < -0.05 else "neutral"
            conf = min(0.95, 0.5 + abs(score))
            out[sch["id"]] = {
                "regime": {"value": regime, "confidence": 0.7},
                "direction": {"value": direction, "confidence": round(conf, 4)},
                "toxic_flow": {"value": abs(imb) > 0.9},
                "setup_quality": {"value": 3 if conf > 0.85 else 2 if conf > 0.7 else 1 if conf > 0.6 else 0},
                "risk_state": {"value": "reduce" if dd > 0.1 else "near_limit" if dd > 0.06 else "safe"},
                "version": "stub",
            }
        return out


class HttpJevClient:
    def __init__(self, url: str = "https://api.typesafe.ai/v1/systemone",
                 model: str = "jev-1.13.0", timeout_s: float = 0.5, max_workers: int = 8):
        self.url, self.model, self.timeout_s = url, model, timeout_s
        self.key = os.environ.get("TYPESAFE_API_KEY", "")
        self._pool = ThreadPoolExecutor(max_workers=max_workers)

    def _to_request(self, prompt: str, schema: dict) -> dict:  # UNVERIFIED shape
        return {"model": self.model, "input": f"{schema['context']}\nSTATE: {prompt}",
                "schema": schema["fields"]}

    def _normalize(self, resp: dict) -> dict | None:  # UNVERIFIED shape
        return resp.get("output") if isinstance(resp, dict) else None

    def _one(self, prompt: str, schema: dict) -> dict | None:
        req = urllib.request.Request(
            self.url, data=json.dumps(self._to_request(prompt, schema)).encode(),
            headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as r:
                return self._normalize(json.loads(r.read()))
        except Exception:
            return None  # fail closed -> HOLD

    def evaluate_many(self, state, schemas):
        futs = {s["id"]: self._pool.submit(self._one, state[s["id"].split("@")[0]], s) for s in schemas}
        return {k: f.result() for k, f in futs.items()}
