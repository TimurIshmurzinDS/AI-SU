# QLoRA v0.2.2 structural generation diagnostic

Generated: `2026-09-29T04:07:41.806768+00:00`

Scope: 11 internal-calibration prompts selected before model inspection: all eight A-or-B truncations plus all three shared strict-schema failures. DEV and FINAL TEST were not used.

## Base/A/B results

| Metric | Base | A ordinary | B balanced |
|---|---:|---:|---:|
| Object-vs-array logit margin, mean | 18.420455 | 8.306818 | 7.965909 |
| Object-vs-array logit margin, min | 17.125000 | 6.500000 | 6.375000 |
| Object token preferred | 11 | 11 | 11 |
| Object token probability, mean | 0.000548 | 0.999572 | 0.999172 |
| Array token probability, mean | 0.000000 | 0.000392 | 0.000486 |
| Correct target mean token NLL | 2.175343 | 0.733131 | 0.742559 |
| Tools-only fragment mean token NLL | 11.052681 | 5.332179 | 4.774292 |
| Correct target lower NLL | 11 | 11 | 11 |
| Unforced strict-valid | 10 | 6 | 2 |
| Unforced object-started | 11 | 11 | 11 |
| Unforced array-started | 0 | 0 | 0 |
| Unforced max-token invalid | 0 | 2 | 6 |
| Forced `{` strict-valid | 10 | 7 | 1 |
| Forced `{` max-token invalid | 0 | 1 | 6 |

## Teacher-forced schema-position NLL

| Position | Base | A ordinary | B balanced |
|---|---:|---:|---:|
| `opening_brace` | 8.208032 | 0.000460 | 0.000792 |
| `decision` | 3.819174 | 0.000304 | 0.004199 |
| `answer` | 2.409352 | 0.060168 | 0.129919 |
| `citations` | 1.909207 | 0.088590 | 0.155498 |
| `tools` | 0.384406 | 0.000087 | 0.000861 |
| `resolved_entity_ids` | 0.365848 | 0.023875 | 0.148906 |
| `unsupported_claims` | 0.973595 | 0.093604 | 0.073415 |
| `closing_brace` | 0.092149 | 0.000631 | 0.011787 |
| `eos` | 0.000000 | 0.000000 | 0.000001 |

## Conclusion

The current failure is not an object-versus-array opening-token problem. A and B prefer and actually emit an object start on every selected prompt, and teacher forcing favors the complete six-key target over the tools-only fragment on 11/11 prompts for all variants. Forcing a literal opening brace is not a sufficient repair. The observed failures occur later in autoregressive decoding, dominated by duplicate/runaway resolved_entity_ids and incomplete object termination.

### VERIFIED FACT

- The corrected first-token comparison uses Qwen tokens 4913 (`{"`) and 1183 (`["`).
- Base, A, and B prefer the object-start token over the array-start token on 11/11 selected prompts.
- A and B actually start unforced generation with a JSON object on 11/11 prompts; neither starts with an array.
- The correct complete target has lower mean teacher-forced token NLL than the tools-only fragment on 11/11 prompts for base, A, and B.
- Forcing `{` changes A strict-valid completions from 6/11 to 7/11 and B from 2/11 to 1/11; it does not remove the failure.
- A unforced failures comprise three duplicate-entity-ID objects and two truncated objects; B has three duplicate-entity-ID objects and six truncated objects in this selected set.
- DEV and FINAL TEST were not read or used.

### SUPPORTED HYPOTHESIS

- The 100-step adapters overfit or destabilize entity-ID value generation despite learning the outer schema/key tokens.
- The capped semantic-balanced plan aggravates late-sequence entity-ID degeneration relative to ordinary shuffle.
- A next intervention should target value-copy/boundary stability as one controlled variable, not merely force an opening brace or diversify correct tools tuples.

### NOT TESTED

- A structural training intervention such as field-boundary weighting or schema/value-copy reinforcement.
- Whether a lower learning rate alone removes entity-ID degeneration.
- Frozen DEV performance of A or B, because neither passed calibration.
- FINAL TEST or a new unseen holdout.
