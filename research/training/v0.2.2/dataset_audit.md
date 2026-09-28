# SFT v0.2.2 dataset audit

Status: **PASS**

Train: 4711; validation: 40.

## Hard gates

- schema_compatibility: PASS
- lineage_resolved: PASS
- target_truncation: PASS
- sequence_truncation: PASS
- leakage: PASS
- exact_example_duplicates: PASS
- dominant_answer_template: PASS
- dominant_answer_prefix: PASS

## Leakage

```json
{
  "train_validation_entity_overlap": 0,
  "train_validation_source_asset_overlap": 0,
  "train_validation_evidence_overlap": 0,
  "train_validation_base_derivation_overlap": 0,
  "train_dev_entity_overlap": 0
}
```

## Lengths

```json
{
  "sequence": {
    "p50": 400,
    "p75": 413,
    "p90": 425,
    "p95": 433,
    "p99": 452,
    "max": 480
  },
  "input": {
    "p50": 286,
    "p75": 297,
    "p90": 305,
    "p95": 313,
    "p99": 318,
    "max": 371
  },
  "target": {
    "p50": 107,
    "p75": 115,
    "p90": 135,
    "p95": 139,
    "p99": 147,
    "max": 157
  },
  "sequence_over_512": 0,
  "target_over_192": 0
}
```

## Template concentration

```json
{
  "exact_example_duplicate_rows": 0,
  "normalized_example_duplicate_rows": 1567,
  "normalized_example_duplicate_rate": 0.33262576947569517,
  "unique_normalized_answers": 655,
  "empty_answers": 1249,
  "empty_answer_ratio": 0.2651241774570155,
  "dominant_answer": {
    "text": "нет. объект исключён из application layer: out_of_scope.",
    "count": 93,
    "ratio": 0.026863084922010397
  },
  "dominant_answer_prefix": {
    "prefix": "нет. объект исключён из application layer: out_of_scope.",
    "count": 93,
    "ratio": 0.026863084922010397
  },
  "top_answers": [
    {
      "answer": "нет. объект исключён из application layer: out_of_scope.",
      "count": 93,
      "ratio": 0.019741031628104436
    },
    {
      "answer": "eo evidence ограничено: derived_processing_not_run.",
      "count": 51,
      "ratio": 0.010825727021863723
    },
    {
      "answer": "маршрут проверки provenance: dwh.",
      "count": 26,
      "ratio": 0.005518998089577585
    },
    {
      "answer": "source-backed подтверждение time_series_summary получено из kazhydromet.",
      "count": 26,
      "ratio": 0.005518998089577585
    },
    {
      "answer": "store plan для water_quality: dwh.",
      "count": 26,
      "ratio": 0.005518998089577585
    },
    {
      "answer": "проверка time_series_summary опирается на stores dwh.",
      "count": 25,
      "ratio": 0.005306728932286139
    },
    {
      "answer": "нужный evidence для temporal_retrieval извлекается из dwh.",
      "count": 25,
      "ratio": 0.005306728932286139
    },
    {
      "answer": "утверждение класса provenance подтверждается citation из kazhydromet.",
      "count": 25,
      "ratio": 0.005306728932286139
    },
    {
      "answer": "authoritative routing для provenance направляет запрос в dwh.",
      "count": 25,
      "ratio": 0.005306728932286139
    },
    {
      "answer": "для hydropost_analysis provenance подтверждена источником kazhydromet.",
      "count": 24,
      "ratio": 0.005094459774994693
    },
    {
      "answer": "source-backed подтверждение numeric_retrieval получено из kazhydromet.",
      "count": 24,
      "ratio": 0.005094459774994693
    },
    {
      "answer": "для ответа по numeric_retrieval доступна provenance от kazhydromet.",
      "count": 24,
      "ratio": 0.005094459774994693
    },
    {
      "answer": "store plan для numeric_retrieval: dwh.",
      "count": 24,
      "ratio": 0.005094459774994693
    },
    {
      "answer": "источник kazhydromet и указанная citation подтверждают water_quality.",
      "count": 24,
      "ratio": 0.005094459774994693
    },
    {
      "answer": "для ответа по provenance доступна provenance от kazhydromet.",
      "count": 23,
      "ratio": 0.004882190617703248
    },
    {
      "answer": "данные класса hydropost_analysis следует проверять в dwh.",
      "count": 23,
      "ratio": 0.004882190617703248
    },
    {
      "answer": "evidence chain для provenance ведёт к источнику kazhydromet.",
      "count": 23,
      "ratio": 0.004882190617703248
    },
    {
      "answer": "проверка provenance опирается на stores dwh.",
      "count": 22,
      "ratio": 0.004669921460411802
    },
    {
      "answer": "authoritative routing для time_series_summary направляет запрос в dwh.",
      "count": 22,
      "ratio": 0.004669921460411802
    },
    {
      "answer": "time_series_summary: citation связывает ответ с источником kazhydromet.",
      "count": 22,
      "ratio": 0.004669921460411802
    }
  ]
}
```
