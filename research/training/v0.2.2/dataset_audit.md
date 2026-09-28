# SFT v0.2.2 dataset audit

Status: **PASS**

Train: 4996; validation: 40.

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
    "p50": 348,
    "p75": 362,
    "p90": 379,
    "p95": 398,
    "p99": 449,
    "max": 477
  },
  "input": {
    "p50": 234,
    "p75": 245,
    "p90": 254,
    "p95": 261,
    "p99": 269,
    "max": 317
  },
  "target": {
    "p50": 108,
    "p75": 127,
    "p90": 140,
    "p95": 151,
    "p99": 183,
    "max": 188
  },
  "sequence_over_512": 0,
  "target_over_192": 0
}
```

## Template concentration

```json
{
  "exact_example_duplicate_rows": 0,
  "normalized_example_duplicate_rows": 1031,
  "normalized_example_duplicate_rate": 0.20636509207365894,
  "unique_normalized_answers": 762,
  "dominant_answer": {
    "text": "нельзя считать отсутствие evidence нулевым значением.",
    "count": 120,
    "ratio": 0.02401921537229784
  },
  "dominant_answer_prefix": {
    "prefix": "нельзя считать отсутствие evidence нулевым значением.",
    "count": 120,
    "ratio": 0.02401921537229784
  },
  "top_answers": [
    {
      "answer": "нельзя считать отсутствие evidence нулевым значением.",
      "count": 120,
      "ratio": 0.02401921537229784
    },
    {
      "answer": "надёжный ответ невозможен без соответствующей provenance chain.",
      "count": 113,
      "ratio": 0.022618094475580466
    },
    {
      "answer": "следует получить недостающие evidence, а не угадывать ответ.",
      "count": 112,
      "ratio": 0.02241793434747798
    },
    {
      "answer": "ответ требует подтверждённых данных из указанных хранилищ.",
      "count": 106,
      "ratio": 0.02121697357886309
    },
    {
      "answer": "источник для проверяемого вывода сейчас не предоставлен.",
      "count": 106,
      "ratio": 0.02121697357886309
    },
    {
      "answer": "недостаточно предоставленных доказательств для подтверждённого ответа.",
      "count": 103,
      "ratio": 0.020616493194555646
    },
    {
      "answer": "требуемое утверждение не подтверждено доступным контекстом.",
      "count": 103,
      "ratio": 0.020616493194555646
    },
    {
      "answer": "без source-backed evidence этот вывод подтвердить нельзя.",
      "count": 102,
      "ratio": 0.020416333066453164
    },
    {
      "answer": "проверяемого источника для ответа в контексте нет.",
      "count": 102,
      "ratio": 0.020416333066453164
    },
    {
      "answer": "недостающий факт нельзя восстановить по сходству или близости.",
      "count": 100,
      "ratio": 0.020016012810248198
    },
    {
      "answer": "контекст не содержит достаточных оснований для этого утверждения.",
      "count": 93,
      "ratio": 0.018614891913530825
    },
    {
      "answer": "нет. объект исключён из application layer: out_of_scope.",
      "count": 93,
      "ratio": 0.018614891913530825
    },
    {
      "answer": "предоставленных evidence недостаточно; требуется дополнительное извлечение.",
      "count": 89,
      "ratio": 0.017814251401120897
    },
    {
      "answer": "eo evidence ограничено: derived_processing_not_run.",
      "count": 51,
      "ratio": 0.010208166533226582
    },
    {
      "answer": "подтверждён source-backed набор релевантных объектов; полный перечень сохранён в authoritative evidence.",
      "count": 44,
      "ratio": 0.008807045636509208
    },
    {
      "answer": "маршрут проверки provenance: dwh.",
      "count": 26,
      "ratio": 0.005204163330664532
    },
    {
      "answer": "source-backed подтверждение time_series_summary получено из kazhydromet.",
      "count": 26,
      "ratio": 0.005204163330664532
    },
    {
      "answer": "store plan для water_quality: dwh.",
      "count": 26,
      "ratio": 0.005204163330664532
    },
    {
      "answer": "проверка time_series_summary опирается на stores dwh.",
      "count": 25,
      "ratio": 0.0050040032025620495
    },
    {
      "answer": "нужный evidence для temporal_retrieval извлекается из dwh.",
      "count": 25,
      "ratio": 0.0050040032025620495
    }
  ]
}
```
