# PLAN (Phase 3) — status

| # | Task | Acceptance test | Status |
|---|---|---|---|
| 1 | Frozen hard limits | `test_limits_cannot_be_loosened` | done |
| 2 | Causal state engine, <400-token snapshot | `test_state.py`, `test_no_lookahead` | done |
| 3 | Typed Jev schema, fail-closed parser | `test_malformed_jev_output_fails_closed` | done |
| 4 | Gate (q>=2, conf>0.80, safe, not toxic, thesis direction) | `test_gate_blocks[*]` | done |
| 5 | Model risk_state can only tighten | `test_model_cannot_loosen_code_risk_state` | done |
| 6 | Isotonic calibration -> quarter-Kelly; probe size until calibrated | `test_kelly`, `test_isotonic_monotone`, `test_calibrated_no_edge_holds` | done |
| 7 | Risk layer: DD 15% kill (persists), daily loss, caps, stale, spread, reduce-only | `test_risk.py` | done |
| 8 | Crisis: flatten first, escalate second | `test_crisis_flattens_then_escalates` | done |
| 9 | Paper broker with fees+slippage, consistent accounting | `test_runs_and_accounting_consistent` | done |
| 10 | Nightly review -> proposal only | `test_review_produces_proposal_without_applying` | done |
| 11 | Walk-forward promotion + human `--approve` | `promote.py` (manual) | done, needs test |
| 12 | Theses from research, operator-approved | `config/theses.json` | **blocked on research + your approval** |
| 13 | Verify Jev wire format vs TypeSafe docs; pin `jev-1.13.0` | live call returns parseable Decision | **blocked: need docs + key** |
| 14 | Recorded live order-book feed for paper | replay file from a real venue | **blocked: exchange hosts denied in this sandbox** |
| 15 | Funding/OI/basis fields in snapshot (perps) | causal test | todo |
| 16 | Kill-switch drill + 4-week paper run | SPEC §6 criteria | todo |

## Nightly loop (Phase 6)
```
00:05 UTC  python -m agent.review  --logs logs/ --out review/proposals --horizon 15
           -> Brain (Opus) reads proposal + escalations.jsonl, drafts schema/thesis edits as a PR
           python -m agent.promote --logs logs/            # walk-forward check
           human: python -m agent.promote --logs logs/ --approve
```
Schema wording changes bump `SCHEMA_VERSION`. Decisions are logged with the schema id, so
calibration is never mixed across versions.
