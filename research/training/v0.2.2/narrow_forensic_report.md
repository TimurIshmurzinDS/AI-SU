# Narrow forensic check before the next v0.2.2 run

Scope: saved tools-only DEV failures, TRAIN labels/collation, frozen inference path,
target exposure, and preparation of one controlled sampler comparison. No new
training was started. FINAL TEST was not read.

## VERIFIED FACT

### 1. The model generates the tools-only array

- The historical evaluator persisted decoded raw text, but not historical token
  IDs. Therefore the exact historical IDs cannot be recovered.
- A deterministic replay was run for the seven saved E-arm failures against the
  same checkpoint, using the same prompts, bounded evidence, chat-template call,
  greedy decoding, token limits, and EOS configuration.
- Replay matched the saved raw response and saved parsed prediction in 7/7 cases.
- In all seven replays the raw continuation token IDs were:
  `[1183,67,1312,2198,4439,1999,2198,776,1037,681,1341,151645]`.
- Before stripping or parser invocation they decode to
  `["dwh","graphdb","provenance"]`. Token `151645` is EOS at position 11;
  generation did not hit `max_new_tokens=192`.
- The parser considers the raw JSON array, identifies it as a list, and rejects
  it because the contract requires an object. It does not extract or synthesize
  this array from a larger response. Its fallback prediction contains
  `NON_JSON_MODEL_OUTPUT` and an empty `tools` field.
- Classification: **DECISION_SCHEMA_ERROR** (more precisely, model-generated
  top-level response-schema error), not EMPTY/TRUNCATED_OUTPUT and not a parser-
  generated array. The saved scorer then gives `answer_correct=0`,
  `store_selection_correct=0`, and `provenance_correct=0` in all seven cases.

Machine-readable trace:
`research/training/v0.2.2/tools_only_pipeline_trace.json` (SHA-256
`e1348b7b3f3fbf9139d193c2bfc6c96161a6822547bd511300888402fbe9860b`).

### 2. TRAIN supervision contains the complete response object

- All 46 TRAIN examples whose exact target tools tuple is
  `["dwh","graphdb","provenance"]` were traced after tokenizer and collator.
- They span `CROSS_STORE_HPP_HYDROLOGY`, `HPP_RESERVOIR_RESOLUTION`,
  `HPP_RIVER_RESOLUTION`, and `HPP_STATION_SELECTION`.
- Every label span starts at the assistant response boundary, contains the full
  six-key JSON object, and ends with EOS. The collator preserves every supervised
  token; prompt/padding positions remain `-100`.
- Result: 46/46 full spans valid. The observed tools-only output is not explained
  by supervising only an inner `tools` field.

### 3. Frozen inference prefix matches the training construction

- Training and inference both call the same Qwen tokenizer chat template with
  `add_generation_prompt=True` and `enable_thinking=False`.
- The actual decoded prefix ends with
  `<|im_start|>assistant\n<think>\n\n</think>\n\n`. This empty thinking scaffold is
  emitted by the Qwen template even with thinking disabled; it is present in both
  paths and is not an observed train/inference mismatch.
- Inference is greedy (`do_sample=False`), uses the configured tokenizer EOS and
  pad IDs, and stops normally on EOS for all seven replayed failures.
- The frozen evaluation contract and parser were not changed.

### 4. The 20.1% exact target is a legitimate D-arm control target

Most frequent exact target (946/4711, 20.0807%):

```json
{"decision":"INSUFFICIENT","answer":"","citations":[],"tools":["dwh"],"resolved_entity_ids":[],"unsupported_claims":["EVIDENCE_NOT_SUPPLIED"]}
```

It is used for 946 distinct questions, all in no-evidence D mode, across these
different situations:

- station hydrology 600: numeric retrieval 150, time-series summary 150,
  hydropost analysis 150, temporal retrieval 150;
- water quality 150;
- provenance 150;
- out-of-scope controls 36;
- HPP capacity 4 and HPP generation 6.

Behavior labels are ABSTAIN 486 and RETRIEVE_MORE 460. Repetition is therefore
real exposure concentration, but the target itself is a correct common response
to many distinct no-evidence controls. It is not automatically a labeling error.

### 5. Controlled comparison is prepared, immutable by file hash, and not run

- Internal calibration: 201 examples; comparison candidate pool: 4510 examples.
  Neither sample plan contains a calibration index. Shared evidence/base-
  derivations between calibration and candidate TRAIN: 0.
- Ordinary shuffle plan: 100 optimizer steps, 16 micro-samples/step, 1600 unique
  rows, SHA-256
  `f7c1acd9256ed618d0f83ac40fa071de9a3a9181afb6a145826bbf4a6c194f82`.
- Capped semantic-balanced plan: the same size and no replacement, SHA-256
  `fadcec8db7eb43fb1a843f96242e7be9f629041bc3593cd7bb36393992b3f559`.
- The balanced plan caps exact/normalized/structural/semantic target exposure;
  it does **not** cap or diversify the tools tuple. Correct six-key schemas and
  required tools arrays are preserved unchanged.
- Every optimizer-step line records dataset indices and example IDs. The runner
  validates both against the v0.2.2 dataset and records plan hash, consumed
  offset, next optimizer step, remaining samples, and next indices on resume.
- Resume suffixes were checked at global steps 0, 1, 37, 99, and 100 for both
  plans. Regression tests for plan boundaries/resume pass: 2/2.
- Candidate selection order is fixed: run both candidates with identical model,
  LoRA, optimizer, scheduler, seed, step count, and frozen response contract;
  evaluate internal calibration first; only then permit frozen DEV. FINAL TEST is
  prohibited.

Preflight status: `READY_NOT_RUN`. See
`research/training/v0.2.2/comparison/preflight.json`.

## SUPPORTED HYPOTHESIS

- For these seven deterministic replays, the tools-only collapse is localized to
  model generation rather than parser extraction or collator span corruption.
- Exposure concentration may contribute to the failure, but the observed change
  from 6/52 to 7/52 and a reconstructed earlier sampling trace do not establish
  causal responsibility for aggressive weighting.
- A capped semantic-balanced sample trajectory is a reasonable controlled test
  because it changes semantic/task exposure while leaving response schemas and
  tools requirements intact. Only the prepared A/B result can test that
  hypothesis.

## NOT TESTED

- Exact historical generated token IDs: the historical evaluator did not log
  them. Replay IDs are exact for the deterministic replay, not retroactive proof
  of unlogged bytes.
- Causal effect of ordinary shuffle versus capped semantic-balanced sampling: no
  candidate training has run.
- Internal-calibration, frozen-DEV, or loss comparison between the two candidates.
- Eight rare task families absent from the 201-row calibration split:
  `ABSTENTION`, `CONFLICT`, `CROSS_STORE_HPP_HYDROLOGY`,
  `HYDROLOGY_GENERATION_ALIGNMENT`, `LAGGED_ASSOCIATION`, `MISSING_EVIDENCE`,
  `PARTIAL_EVIDENCE`, and `TEMPORAL_OVERLAP`. Each is confined to one
  evidence/base-derivation component; moving it would remove that family from
  candidate TRAIN, while splitting it would leak sibling derivations. These
  families must not be claimed as calibration-validated.
- Strict source-asset-isolated calibration: all rows form one connected component
  through shared source assets. Entity/source overlap is reported, not concealed.
- FINAL TEST: intentionally not accessed.
