"""Escalation to the Brain (Opus). By the time anything lands here, risk has already been cut.

The default sink is an append-only JSONL queue. A Claude Code session (or the operator)
consumes it for a deep re-read. That re-read can only produce a thesis/schema proposal;
it never places orders. To make escalation near-real-time, implement `Escalator` with a
call to your model and keep the same contract: the output is a proposal, not an action.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Protocol


class Escalator(Protocol):
    def escalate(self, record: dict) -> None: ...


class JsonlEscalator:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def escalate(self, record: dict) -> None:
        with self.path.open("a") as f:
            f.write(json.dumps(record) + "\n")
