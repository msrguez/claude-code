# SPEC — Autonomous Crypto Agent (Phase 1)

Status: **PAPER TRADING ONLY.** No code path places a live order. Going live is a
separate, human-approved decision after the criteria in §6 are met.

## 1. Objective
Trade a small universe of liquid crypto perpetual futures and spot pairs. The direction
comes from slow, researched theses (`config/theses.json`), and entry and exit timing
comes from a fast per-bar classifier (Jev). Survival comes before profit.

## 2. Non-goals
- High-frequency trading and market making. At retail fees we can't compete there.
- Microcaps or anything without deep two-sided books.
- Letting any model set limits, sizes, or side effects.
- Automatically deploying strategy or schema changes.

## 3. Roles
| Layer | Owner | Responsibility |
|---|---|---|
| Brain | Opus (offline / escalation) | research, theses, code, nightly proposals |
| Reflex | Jev (per bar) | typed judgement only: regime, direction, toxic_flow, setup_quality, risk_state |
| Code | this repo | state, gating, sizing, risk, execution, logging |

## 4. Hard limits (code-only, `src/agent/config.py::RiskLimits`)
| Limit | Value |
|---|---|
| Max drawdown from equity peak | 15% → kill switch trips, flatten |
| Max daily loss | 3% of start-of-day equity → no new risk until next UTC day |
| Max position notional per symbol | 10% of equity |
| Max gross notional | 30% of equity |
| Max single order notional | 5% of equity |
| Per-position stop | 4% adverse move from entry → forced exit |
| Kelly multiplier | 0.25 (hard ceiling) |
| Stale data | snapshot older than 5 s → no new orders |
| Max spread | 15 bps → no new orders |

The kill switch persists to disk, so a restart does **not** clear it. Only a human
resets it by deleting the file.

## 5. Decision gate (code)
Enter only if all of these hold: `setup_quality >= 2`, `direction_conf > 0.80`, code
risk_state == model risk_state == `safe`, `toxic_flow == false`, the regime is not
`crisis`, and the direction matches the thesis's allowed direction.
Escalate to Brain if `direction_conf < 0.60` or `regime == crisis`. In a crisis, code
cuts exposure **first** and escalates afterward.

## 6. Promotion criteria (paper → live; human decision)
- At least 300 gated paper decisions over at least 4 weeks
- Brier score of calibrated p below the base-rate Brier, out-of-sample (walk-forward)
- Positive expectancy **after** modelled fees and slippage, with a 95% bootstrap CI excluding 0
- Zero risk-layer violations; kill switch tested by a drill

## 7. Acceptance tests
See `docs/PLAN.md`. Every hard limit has a test proving that model output cannot bypass it.
