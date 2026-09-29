# QLoRA v0.2.2 sampling comparison

Generated: `2026-09-29T04:07:41.737708+00:00`

DEV was not used. FINAL TEST was not read or used.

## Training sanity

| Metric | A ordinary | B balanced |
|---|---:|---:|
| Optimizer steps | 100 | 100 |
| Unique samples | 1600 | 1600 |
| Mean loss | 1.112097 | 1.025260 |
| First 10 loss | 1.749530 | 0.963190 |
| Last 10 loss | 0.903000 | 1.240090 |
| Last 25 loss | 0.920884 | 1.175312 |
| SFT validation loss | 0.628961 | 0.620771 |
| Grad norm range | 0.207161–1.671157 | 0.174271–1.035587 |
| Peak VRAM bytes | 11031946752 | 11031969792 |
| NaN / OOM | False / False | False / False |

Loss is reported only as an optimization sanity check and was not used for candidate selection.

## Internal calibration (201 examples)

| Metric | A ordinary | B balanced |
|---|---:|---:|
| JSON parse | 99.00% | 97.01% |
| Six-key complete | 99.00% | 97.01% |
| Strict schema | 94.03% | 94.53% |
| Tools-only arrays | 0 | 0 |
| Truncated JSON | 2 | 6 |
| Empty outputs | 0 | 0 |
| Malformed objects | 10 | 5 |
| Decision accuracy | 96.02% | 97.01% |
| Tools exact | 79.60% | 72.14% |
| Citations exact | 97.51% | 96.52% |
| Entity IDs exact | 35.82% | 27.86% |
| Unsupported claims exact | 97.01% | 86.57% |
| Unexpected unsupported rate | 2.99% | 13.43% |
| All six fields exact | 9.95% | 1.00% |
| Top exact generated output | 23.38% | 7.96% |
| Schema collapse | 5.97% | 5.47% |

## Gate and conclusion

- Candidate A calibration gate: **FAIL** — `truncated_json_eq_0`.
- Candidate B calibration gate: **FAIL** — `json_parse_rate_gte_0_98, six_key_complete_rate_gte_0_98, truncated_json_eq_0, unexpected_unsupported_claim_rate_lte_0_10`.
- DEV gate: **FAIL**.
- Full-training gate: **FAIL**.
- Comparative causal label: **CASE_B_ORDINARY_CLEARLY_BETTER_BUT_CALIBRATION_GATE_FAILED**.

Ordinary sampling is clearly safer than the tested capped semantic-balanced plan on the controlled calibration comparison, but neither candidate satisfies the frozen internal gate. Balanced sampling is therefore rejected; A is not promoted to DEV. This experiment supports harm from this balanced design, but does not establish that sampling caused the historical tools-only failures because neither candidate produced a tools-only array on this calibration split.

## Epistemic status

### VERIFIED FACT

- Both 100-step runs completed from fresh adapters with 1600 unique planned rows and no NaN/OOM.
- A and B were evaluated on the same 201 example IDs with identical expected objects.
- Neither A nor B generated a raw tools-only JSON array on internal calibration.
- A produced 2 truncated JSON responses; B produced 6.
- A failed the hard gate on truncation; B failed parse, six-key, truncation, and unsupported-claim checks.
- DEV was not run and FINAL TEST was not read or used for this comparison.

### SUPPORTED HYPOTHESIS

- The tested capped semantic-balanced plan worsens schema-boundary stability and unsupported-claim safety relative to ordinary shuffle.
- Repeated or runaway entity-ID generation is a material contributor to the observed truncation/schema failures.

### NOT TESTED

- Whether sampling caused the historical tools-only DEV collapse.
- Frozen DEV performance of either 100-step candidate.
- FINAL TEST or a new unseen holdout performance.
- Whether a structural generation intervention fixes the boundary failures.
