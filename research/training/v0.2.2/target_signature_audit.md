# QLoRA v0.2.2 target-signature forensic audit

Generated: `2026-09-29T00:43:04.880789+00:00`  
Scope: TRAIN only. Frozen DEV content and FINAL TEST were not read.

## Dataset target diversity

| Metric | Count |
|---|---:|
| TRAIN examples | 4711 |
| Exact full targets | 3326 |
| Normalized full targets | 266 |
| Structural signatures | 21 |
| Semantic signatures | 75 |
| Tools-array patterns | 6 |

## Focus tools pattern

Pattern: `['dwh','graphdb','provenance']`

| Metric | Value |
|---|---:|
| Dataset rows | 46 |
| Dataset share | 0.0098 |
| Unique exact full targets | 13 |
| Unique task families | 4 |
| Unique decisions | 2 |

## Projected 100-step exposure (1600 micro-samples)

| Metric | Unweighted baseline projection | Aggressive weighted projection |
|---|---:|---:|
| Focus tools exposures | 19 | 73 |
| Focus share | 0.0119 | 0.0456 |
| Unique focus full targets | 6 | 13 |
| Consecutive focus pairs | 0 | 1 |
| Windows with 2+ focus rows | 2 | 19 |
| Maximum in one 16-row optimizer window | 2 | 3 |

The baseline sequence is explicitly a deterministic reconstruction because the earlier run did not persist sample indices. The weighted sequence exactly reproduces the configured seed-pinned `WeightedRandomSampler`.

## Collapse evidence

- Previous smoke tools-only outputs: **6 / 52**.
- Aggressive weighted smoke tools-only outputs: **7 / 52**.
- Weighted smoke also produced **1** truncated JSON output.
- Focus tools exposure multiplier: **3.842x**.
- Conclusion: **SUPPORTED: aggressive sampling increased the repeated tools-pattern exposure and optimizer-window concentration while tools-only failures increased from 6 to 7. This is strong mechanistic evidence, not proof from loss correlation alone.**

## Gate

Domain balance without target diversity: **FAIL**.

Reasons:
- Aggressive domain weighting increased internal tools-pattern concentration.
- Seven tools-only outputs and one truncated JSON remained on frozen DEV.
- Domain exposure improved without sufficient full-target/template diversity.
