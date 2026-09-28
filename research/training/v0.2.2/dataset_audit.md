# SFT v0.2.2 dataset audit

Status: **PASS**

Train: 4991; validation: 40.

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
    "p50": 402,
    "p75": 416,
    "p90": 433,
    "p95": 452,
    "p99": 501,
    "max": 511
  },
  "input": {
    "p50": 288,
    "p75": 298,
    "p90": 308,
    "p95": 315,
    "p99": 323,
    "max": 371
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
  "normalized_example_duplicate_rate": 0.2065718292927269,
  "unique_normalized_answers": 759,
  "dominant_answer": {
    "text": "нельзя считать отсутствие evidence нулевым значением.",
    "count": 120,
    "ratio": 0.024043277900220397
  },
  "dominant_answer_prefix": {
    "prefix": "нельзя считать отсутствие evidence нулевым значением.",
    "count": 120,
    "ratio": 0.024043277900220397
  },
  "top_answers": [
    {
      "answer": "нельзя считать отсутствие evidence нулевым значением.",
      "count": 120,
      "ratio": 0.024043277900220397
    },
    {
      "answer": "надёжный ответ невозможен без соответствующей provenance chain.",
      "count": 113,
      "ratio": 0.022640753356040873
    },
    {
      "answer": "следует получить недостающие evidence, а не угадывать ответ.",
      "count": 112,
      "ratio": 0.02244039270687237
    },
    {
      "answer": "ответ требует подтверждённых данных из указанных хранилищ.",
      "count": 106,
      "ratio": 0.02123822881186135
    },
    {
      "answer": "источник для проверяемого вывода сейчас не предоставлен.",
      "count": 106,
      "ratio": 0.02123822881186135
    },
    {
      "answer": "недостаточно предоставленных доказательств для подтверждённого ответа.",
      "count": 103,
      "ratio": 0.02063714686435584
    },
    {
      "answer": "требуемое утверждение не подтверждено доступным контекстом.",
      "count": 103,
      "ratio": 0.02063714686435584
    },
    {
      "answer": "без source-backed evidence этот вывод подтвердить нельзя.",
      "count": 102,
      "ratio": 0.02043678621518734
    },
    {
      "answer": "проверяемого источника для ответа в контексте нет.",
      "count": 102,
      "ratio": 0.02043678621518734
    },
    {
      "answer": "недостающий факт нельзя восстановить по сходству или близости.",
      "count": 100,
      "ratio": 0.02003606491685033
    },
    {
      "answer": "контекст не содержит достаточных оснований для этого утверждения.",
      "count": 93,
      "ratio": 0.018633540372670808
    },
    {
      "answer": "нет. объект исключён из application layer: out_of_scope.",
      "count": 93,
      "ratio": 0.018633540372670808
    },
    {
      "answer": "предоставленных evidence недостаточно; требуется дополнительное извлечение.",
      "count": 89,
      "ratio": 0.017832097775996793
    },
    {
      "answer": "eo evidence ограничено: derived_processing_not_run.",
      "count": 51,
      "ratio": 0.01021839310759367
    },
    {
      "answer": "подтверждён source-backed набор релевантных объектов; полный перечень сохранён в authoritative evidence.",
      "count": 44,
      "ratio": 0.008815868563414146
    },
    {
      "answer": "маршрут проверки provenance: dwh.",
      "count": 26,
      "ratio": 0.005209376878381086
    },
    {
      "answer": "source-backed подтверждение time_series_summary получено из kazhydromet.",
      "count": 26,
      "ratio": 0.005209376878381086
    },
    {
      "answer": "store plan для water_quality: dwh.",
      "count": 26,
      "ratio": 0.005209376878381086
    },
    {
      "answer": "проверка time_series_summary опирается на stores dwh.",
      "count": 25,
      "ratio": 0.005009016229212583
    },
    {
      "answer": "нужный evidence для temporal_retrieval извлекается из dwh.",
      "count": 25,
      "ratio": 0.005009016229212583
    }
  ]
}
```
