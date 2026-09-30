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

# AI-Su Qwen3-8B QLoRA v0.2.7

Research adapter for evidence-conditioned structured synthesis in AI-For-Energy. It is not connected to the production Decision Agent; production remains Claude-only.

## Intended contract

The model receives a bounded backend evidence bundle and returns exactly four JSON fields:

```json
{"decision":"SATISFIED","answer":"...","evidence_refs":["E1"],"unsupported_claims":[]}
```

The backend remains authoritative for retrieval, calculations, canonical identifiers, evidence aliases and sufficiency. This adapter must not query databases directly or invent identifiers.

## Base and adapter

- Base: `Qwen/Qwen3-8B`
- Pinned base revision: `b968826d9c46dd6066d109eabc6255188de91218`
- Method: NF4 QLoRA, attention projections, rank 8, alpha 16, dropout 0.05
- Selected checkpoint: v0.2.7 checkpoint-10
- Adapter SHA-256: `aad316676ac9f08451c3c8ee35a6718f910fe876ea84f789f71cf51f3e89ee6a`
- Thinking mode: disabled
- Decoding: greedy, maximum 128 new tokens

## Evaluation

The evaluation contract was frozen in local Git commit `b55d632a69ac7c64a8085b9207fa31b12f049439` before the 97-task FINAL TEST was run.

| Metric | FINAL TEST |
|---|---:|
| Model-owned quality | 96.70% |
| End-to-end system answer correctness | 88.66% |
| Decision correctness | 95.88% |
| Numerical correctness | 93.81% |
| Temporal correctness | 100.00% |
| Semantic correctness | 97.94% |
| Faithfulness | 95.88% |
| Entity coverage | 98.97% |
| Parse errors | 2 / 97 |

The model-owned target exceeded 90%, but the predeclared end-to-end gate required both model-owned and system correctness to be at least 90%. Therefore the overall gate did **not** pass. Six of eleven system failures lacked the required aggregate DWH/GIS evidence at retrieval; two were truncated repetitive JSON generations; the remaining failures were decision or content omissions. See `final_result.json` for the immutable audit.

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

Use the AI-For-Energy task contract and deterministic evidence envelope. Free-form prompting is outside the evaluated use case.

## Limitations

- Research artifact, not production-integrated.
- Not a causal hydrology model and not a substitute for deterministic analytics.
- End-to-end accuracy depends on correct routing and evidence projection.
- May repeat fields until output truncation on uncommon conflict/topology prompts.
- Do not use unsupported numerical statements or identifiers without backend validation.

## Reproducibility files

- `evaluation_contract.json`: frozen pre-FINAL contract and hashes.
- `final_result.json`: exact FINAL metrics, artifact hashes and failure classification.
- `adapter_config.json` and `adapter_model.safetensors`: PEFT adapter.
