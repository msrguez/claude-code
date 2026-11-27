# Paper-only autonomous crypto agent

Brain (Opus: research, code, nightly review) / Reflex (Jev: typed per-bar judgement) / Code (everything that matters).
**No live-order code path exists.** See `docs/SPEC.md`, `docs/ARCHITECTURE.md`, `docs/PLAN.md`.

```bash
cd trading
python3 -m pytest -q                                   # 32 tests
cd src && PYTHONPATH=. python3 -m agent.run_paper --theses ../config/theses.example.json --synthetic 20000 --logs ../logs
PYTHONPATH=. python3 -m agent.review --logs ../logs --out ../review/proposals
```

Kill switch: `logs/KILL_SWITCH` exists → halted, flatten-only. Delete it manually to resume (human decision).
