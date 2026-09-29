# v0.2.2 tools-only pipeline trace

## VERIFIED FACT

- Historical run did not persist generated token IDs; exact historical token IDs are unavailable.
- Deterministic replay used the identical checkpoint, prompt function, chat template call, evidence bounding, greedy generation, token limits, and EOS configuration.
- Replay matched saved raw output for **7/7** tools-only cases.
- In replay, decoded model continuations were JSON arrays for **7/7** cases before parser invocation.
- Parser accepts JSON objects only. It does not extract the tools array from a larger object.
- TRAIN label audit checked **46** matching examples across 4 families.
- Full assistant span, including complete six-key JSON and EOS, was preserved by tokenizer and collator: **True**.
- `enable_thinking=False`; greedy `do_sample=False`; max input/new tokens are `2048`/`192`.

## SUPPORTED HYPOTHESIS

- The tools-only array is a model-generation failure, not parser extraction, for deterministic replays that match saved raw output.
- Repetition/exposure may contribute, but this trace alone does not establish sampler causality because the symptom predates aggressive weighting.

## NOT TESTED

- Exact historical continuation token IDs (not logged by the historical evaluator).
- Controlled causal comparison between ordinary shuffle and capped semantic-balanced sampling.
- Internal calibration performance of either candidate sampler.
- FINAL TEST (intentionally not accessed).
