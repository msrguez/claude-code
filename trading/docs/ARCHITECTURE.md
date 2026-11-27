# ARCHITECTURE (Phase 2)

```
 market data (book updates, ts_received)
        │
        ▼
 StateEngine ── causal: only data with ts_received <= as_of ──► Snapshot (<400 tokens)
        │                                                          │
        │                          theses.json ──► compile_schema ─┤
        │                                                          ▼
        │                                              JevClient.evaluate_many (parallel, 1 call/bar)
        │                                                          │  typed Decision (invalid → HOLD)
        ▼                                                          ▼
 PaperBroker.portfolio ──► RiskLayer.code_risk_state ──► Policy.decide (gate, Kelly via calibrator)
                                    │                              │
                                    ▼                              ▼
                              KillSwitch (disk) ◄────────── RiskLayer.check(order)  ◄── LAST WORD
                                                                   │
                                                                   ▼
                                                    PaperBroker.execute (fees + slippage)
                                                                   │
                                                                   ▼
                                       logs/decisions.jsonl, logs/fills.jsonl, logs/escalations.jsonl
                                                                   │
                                                     nightly: review.py → proposals/ (never auto-applied)
                                                                   │
                                                     promote.py --approve (walk-forward gate + human)
```

## Invariants
1. **Model output is advice only.** Jev's `risk_state` can make the gate *stricter*,
   never looser. The code computes its own risk_state from the portfolio.
2. **RiskLayer.check is the last call before every order**, including exits. When the
   kill switch is tripped, only reduce-only orders pass.
3. **Causality.** Snapshot fields are computed from completed bars and book updates
   with `ts_received <= as_of`. Out-of-order updates raise errors. A test perturbs
   future data and asserts that past decisions are unchanged.
4. **Fail closed.** A Jev timeout, a malformed response, or stale data all mean HOLD.
5. **No auto-deploy.** The nightly review writes proposals. Promotion needs a walk-forward
   win plus an explicit human `--approve`.

## Modules (`src/agent/`)
| File | Purpose |
|---|---|
| `config.py` | frozen RiskLimits, GateConfig, CostModel |
| `state.py` | BookUpdate, StateEngine, Snapshot |
| `schema.py` | Jev schema compiler and Decision parser/validator |
| `jev_client.py` | JevClient protocol, StubJev (deterministic), HttpJevClient (unverified wire format) |
| `sizing.py` | isotonic calibrator (PAV), fractional Kelly |
| `risk.py` | KillSwitch, RiskLayer |
| `policy.py` | gate + escalation logic |
| `broker.py` | PaperBroker (taker fills at touch + slippage + fee) |
| `escalation.py` | escalation queue (JSONL) |
| `loop.py` | Agent orchestrator, ReplayFeed, synthetic feed |
| `review.py` | nightly Brier/calibration/miss analysis → proposal |
| `promote.py` | walk-forward comparison + human approval gate |
