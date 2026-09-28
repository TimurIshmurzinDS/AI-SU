# QLoRA v0.2.1 failure analysis

Read-only forensic audit; frozen benchmark/scorer/evidence were not changed.

## Root cause

SFT assistant targets do not implement the production/evaluator response contract.

## F01_RESPONSE_CONTRACT_MISMATCH — CRITICAL

Every v0.2.1 assistant target is free text while inference requires a six-key JSON object.

Evidence:

```json
{
  "train_examples": 3750,
  "assistant_targets_parse_as_json": 0,
  "assistant_targets_exact_six_key_schema": 0,
  "targets_equal_free_text_grounded_answer": 3750,
  "evaluator_required_keys": [
    "answer",
    "citations",
    "decision",
    "resolved_entity_ids",
    "tools",
    "unsupported_claims"
  ]
}
```

## F02_EVIDENCE_NOT_IN_TRAINING_MESSAGES — CRITICAL

Evidence metadata exists beside messages but is absent from the tokenized prompt and target.

Evidence:

```json
{
  "rows_with_structured_evidence_items": 3750,
  "rows_with_provenance": 3750,
  "rows_with_retrieval_plan": 3750,
  "user_prompts_with_evidence_payload": 0
}
```

## F03_DECISION_VOCABULARY_NOT_TRAINED — CRITICAL

Dataset control labels are not serialized into the assistant target and use a different vocabulary.

Evidence:

```json
{
  "dataset_decision_values": {
    "ANSWER": 3626,
    "ABSTAIN": 124
  },
  "evaluator_allowed_values": [
    "CONFLICTING",
    "INSUFFICIENT",
    "NOT_APPLICABLE",
    "SATISFIED"
  ],
  "decision_field_present_in_assistant_json_targets": 0
}
```

## F04_MASKING_IS_FUNCTIONAL — PASS

Assistant-only masking supervises target tokens and EOS; it is not the collapse cause.

Evidence:

```json
{
  "zero_supervised_token_rows": 0,
  "rows_with_eos_supervised": 3750,
  "mean_masked_fraction": 0.4799893037836639
}
```

## F05_INFERENCE_TEMPLATE_COMPATIBLE_BUT_TARGET_INCOMPATIBLE — HIGH

Chat mechanics agree, but system instructions and serialized assistant behavior do not.

Evidence:

```json
{
  "train_enable_thinking": false,
  "eval_enable_thinking": false,
  "train_add_generation_prompt": true,
  "eval_add_generation_prompt": true,
  "train_target_eos_appended": true,
  "eval_eos_token_configured": true,
  "train_system_prompt_unique": 1,
  "dominant_train_system_prompt_ratio": 1.0,
  "evaluator_system_excerpt": "You are the AI-For-Energy planner/synthesizer for the Ile-Balkhash frozen evidence snapshot. Return one JSON object only and no chain-of-thought."
}
```

## F06_TEMPLATE_COLLAPSE_OBSERVED — CRITICAL

The adapter emits repetitive unsupported templates and malformed/invalid decision outputs on DEV.

Evidence:

```json
{
  "diagnostic_raw_outputs": 20,
  "failure_taxonomy": {
    "OVERFIT_TEMPLATE": 15,
    "EMPTY/TRUNCATED_OUTPUT": 4,
    "DECISION_SCHEMA_ERROR": 1
  },
  "dev_json_parse_rate": 0.9230769230769231,
  "dev_exact_schema_rate": 0.9230769230769231,
  "dev_invalid_decisions": 9
}
```

## Ruled out

- zero-label assistant masking
- thinking-mode mismatch
- missing supervised EOS
- training-sequence truncation
