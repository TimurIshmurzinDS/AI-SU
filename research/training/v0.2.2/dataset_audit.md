# SFT v0.2.2 dataset audit

Status: **PASS**

Train: 4828; validation: 40.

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
    "p50": 294,
    "p75": 308,
    "p90": 319,
    "p95": 327,
    "p99": 343,
    "max": 350
  },
  "input": {
    "p50": 181,
    "p75": 192,
    "p90": 199,
    "p95": 207,
    "p99": 212,
    "max": 227
  },
  "target": {
    "p50": 107,
    "p75": 117,
    "p90": 135,
    "p95": 139,
    "p99": 146,
    "max": 155
  },
  "sequence_over_512": 0,
  "target_over_192": 0
}
```

## Template concentration

```json
{
  "exact_example_duplicate_rows": 0,
  "normalized_example_duplicate_rows": 1027,
  "normalized_example_duplicate_rate": 0.2127174813587407,
  "unique_normalized_answers": 710,
  "dominant_answer": {
    "text": "нельзя считать отсутствие evidence нулевым значением.",
    "count": 120,
    "ratio": 0.024855012427506214
  },
  "dominant_answer_prefix": {
    "prefix": "нельзя считать отсутствие evidence нулевым значением.",
    "count": 120,
    "ratio": 0.024855012427506214
  },
  "top_answers": [
    {
      "answer": "нельзя считать отсутствие evidence нулевым значением.",
      "count": 120,
      "ratio": 0.024855012427506214
    },
    {
      "answer": "надёжный ответ невозможен без соответствующей provenance chain.",
      "count": 113,
      "ratio": 0.02340513670256835
    },
    {
      "answer": "следует получить недостающие evidence, а не угадывать ответ.",
      "count": 112,
      "ratio": 0.0231980115990058
    },
    {
      "answer": "ответ требует подтверждённых данных из указанных хранилищ.",
      "count": 106,
      "ratio": 0.021955260977630488
    },
    {
      "answer": "источник для проверяемого вывода сейчас не предоставлен.",
      "count": 106,
      "ratio": 0.021955260977630488
    },
    {
      "answer": "недостаточно предоставленных доказательств для подтверждённого ответа.",
      "count": 103,
      "ratio": 0.021333885666942835
    },
    {
      "answer": "требуемое утверждение не подтверждено доступным контекстом.",
      "count": 103,
      "ratio": 0.021333885666942835
    },
    {
      "answer": "без source-backed evidence этот вывод подтвердить нельзя.",
      "count": 102,
      "ratio": 0.02112676056338028
    },
    {
      "answer": "проверяемого источника для ответа в контексте нет.",
      "count": 102,
      "ratio": 0.02112676056338028
    },
    {
      "answer": "недостающий факт нельзя восстановить по сходству или близости.",
      "count": 100,
      "ratio": 0.020712510356255178
    },
    {
      "answer": "контекст не содержит достаточных оснований для этого утверждения.",
      "count": 93,
      "ratio": 0.019262634631317315
    },
    {
      "answer": "нет. объект исключён из application layer: out_of_scope.",
      "count": 93,
      "ratio": 0.019262634631317315
    },
    {
      "answer": "предоставленных evidence недостаточно; требуется дополнительное извлечение.",
      "count": 89,
      "ratio": 0.01843413421706711
    },
    {
      "answer": "eo evidence ограничено: derived_processing_not_run.",
      "count": 51,
      "ratio": 0.01056338028169014
    },
    {
      "answer": "подтверждён source-backed набор релевантных объектов; полный перечень сохранён в authoritative evidence.",
      "count": 44,
      "ratio": 0.009113504556752278
    },
    {
      "answer": "маршрут проверки provenance: dwh.",
      "count": 26,
      "ratio": 0.005385252692626346
    },
    {
      "answer": "source-backed подтверждение time_series_summary получено из kazhydromet.",
      "count": 26,
      "ratio": 0.005385252692626346
    },
    {
      "answer": "store plan для water_quality: dwh.",
      "count": 26,
      "ratio": 0.005385252692626346
    },
    {
      "answer": "проверка time_series_summary опирается на stores dwh.",
      "count": 25,
      "ratio": 0.0051781275890637945
    },
    {
      "answer": "нужный evidence для temporal_retrieval извлекается из dwh.",
      "count": 25,
      "ratio": 0.0051781275890637945
    }
  ]
}
```
