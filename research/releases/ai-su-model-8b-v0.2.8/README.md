---
base_model: Qwen/Qwen3-8B
library_name: peft
pipeline_tag: text-generation
tags:
  - peft
  - lora
  - qlora
  - evidence-grounded-generation
  - hydrology
  - energy
license: apache-2.0
---

# AI-Su Qwen3-8B QLoRA v0.2.8

Research adapter for evidence-conditioned structured synthesis in AI-For-Energy. It is not connected to the production Decision Agent; production remains Claude-only.

## Intended contract

The model receives a bounded backend evidence bundle and returns exactly four JSON fields:

```json
{"decision":"SATISFIED","answer":"...","evidence_refs":["E1"],"unsupported_claims":[]}
```

The backend remains authoritative for retrieval, calculations, canonical identifiers, evidence aliases and sufficiency. This adapter must not query databases directly or invent identifiers.

## Base and adapter

- Base: `Qwen/Qwen3-8B`
- Pinned revision: `b968826d9c46dd6066d109eabc6255188de91218`
- Method: NF4 QLoRA, attention projections, rank 8, alpha 16, dropout 0.05
- Adapter SHA-256: `3845a6420a0724ec214df143e3f8a4814cdc7927ee159961e8f34100d714bec6`
- Thinking mode: disabled
- Decoding: greedy, maximum 128 new tokens

## Frozen FINAL evaluation

The candidate and evaluator were frozen in local Git commit `7bad1cd` before the 93-task FINAL TEST was run exactly once.

| Metric | FINAL TEST |
|---|---:|
| End-to-end system answer correctness | 97.85% |
| Model-owned quality | 99.35% |
| Decision correctness | 97.85% |
| Numerical correctness | 100.00% |
| Temporal correctness | 100.00% |
| Semantic correctness | 98.92% |
| Faithfulness | 100.00% |
| Retrieval success | 100.00% |
| Entity coverage | 98.92% |
| Parse errors | 1 / 93 |
| Unknown evidence aliases | 0 |

The 90% quality threshold passed. The stricter all-or-nothing schema/evidence gate did **not** pass because one response embedded `evidence_refs` inside `answer` and omitted the required top-level key. A second response made an incorrect hydrology-closure decision. No post-FINAL contract or scorer changes were made.

## Loading

```python
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer

base_id = "Qwen/Qwen3-8B"
revision = "b968826d9c46dd6066d109eabc6255188de91218"
adapter_id = "TimurIshmurzinDS/AI-Su-model-8b"

tokenizer = AutoTokenizer.from_pretrained(adapter_id)
base = AutoModelForCausalLM.from_pretrained(base_id, revision=revision, device_map="auto")
model = PeftModel.from_pretrained(base, adapter_id)
```

Use the frozen AI-For-Energy evidence contract and deterministic envelope. Free-form prompting is outside the evaluated use case.

## Limitations

- Research artifact, not production-integrated.
- Not a causal hydrology model and not a substitute for deterministic analytics.
- The model can still violate the four-key JSON schema on uncommon topology prompts.
- Backend validation must reject malformed output and unsupported identifiers.

## Reproducibility files

- `evaluation_contract.json`: frozen pre-FINAL contract and hashes.
- `final_result.json`: exact FINAL metrics, artifact hashes and failure classification.
- `adapter_config.json` and `adapter_model.safetensors`: PEFT adapter.
