# SFT v0.2.2 dataset audit

Status: **PASS**

Train: 4923; validation: 40.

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
    "p50": 347,
    "p75": 361,
    "p90": 373,
    "p95": 387,
    "p99": 412,
    "max": 419
  },
  "input": {
    "p50": 233,
    "p75": 244,
    "p90": 252,
    "p95": 260,
    "p99": 265,
    "max": 279
  },
  "target": {
    "p50": 107,
    "p75": 122,
    "p90": 136,
    "p95": 142,
    "p99": 152,
    "max": 158
  },
  "sequence_over_512": 0,
  "target_over_192": 0
}
```

## Template concentration

```json
{
  "exact_example_duplicate_rows": 0,
  "normalized_example_duplicate_rows": 1021,
  "normalized_example_duplicate_rate": 0.2073938655291489,
  "unique_normalized_answers": 745,
  "dominant_answer": {
    "text": "нельзя считать отсутствие evidence нулевым значением.",
    "count": 120,
    "ratio": 0.02437538086532602
  },
  "dominant_answer_prefix": {
    "prefix": "нельзя считать отсутствие evidence нулевым значением.",
    "count": 120,
    "ratio": 0.02437538086532602
  },
  "top_answers": [
    {
      "answer": "нельзя считать отсутствие evidence нулевым значением.",
      "count": 120,
      "ratio": 0.02437538086532602
    },
    {
      "answer": "надёжный ответ невозможен без соответствующей provenance chain.",
      "count": 113,
      "ratio": 0.022953483648182
    },
    {
      "answer": "следует получить недостающие evidence, а не угадывать ответ.",
      "count": 112,
      "ratio": 0.022750355474304287
    },
    {
      "answer": "ответ требует подтверждённых данных из указанных хранилищ.",
      "count": 106,
      "ratio": 0.021531586431037985
    },
    {
      "answer": "источник для проверяемого вывода сейчас не предоставлен.",
      "count": 106,
      "ratio": 0.021531586431037985
    },
    {
      "answer": "недостаточно предоставленных доказательств для подтверждённого ответа.",
      "count": 103,
      "ratio": 0.020922201909404834
    },
    {
      "answer": "требуемое утверждение не подтверждено доступным контекстом.",
      "count": 103,
      "ratio": 0.020922201909404834
    },
    {
      "answer": "без source-backed evidence этот вывод подтвердить нельзя.",
      "count": 102,
      "ratio": 0.020719073735527116
    },
    {
      "answer": "проверяемого источника для ответа в контексте нет.",
      "count": 102,
      "ratio": 0.020719073735527116
    },
    {
      "answer": "недостающий факт нельзя восстановить по сходству или близости.",
      "count": 100,
      "ratio": 0.020312817387771683
    },
    {
      "answer": "контекст не содержит достаточных оснований для этого утверждения.",
      "count": 93,
      "ratio": 0.018890920170627667
    },
    {
      "answer": "нет. объект исключён из application layer: out_of_scope.",
      "count": 93,
      "ratio": 0.018890920170627667
    },
    {
      "answer": "предоставленных evidence недостаточно; требуется дополнительное извлечение.",
      "count": 89,
      "ratio": 0.018078407475116798
    },
    {
      "answer": "eo evidence ограничено: derived_processing_not_run.",
      "count": 51,
      "ratio": 0.010359536867763558
    },
    {
      "answer": "подтверждён source-backed набор релевантных объектов; полный перечень сохранён в authoritative evidence.",
      "count": 44,
      "ratio": 0.008937639650619542
    },
    {
      "answer": "маршрут проверки provenance: dwh.",
      "count": 26,
      "ratio": 0.005281332520820638
    },
    {
      "answer": "source-backed подтверждение time_series_summary получено из kazhydromet.",
      "count": 26,
      "ratio": 0.005281332520820638
    },
    {
      "answer": "store plan для water_quality: dwh.",
      "count": 26,
      "ratio": 0.005281332520820638
    },
    {
      "answer": "проверка time_series_summary опирается на stores dwh.",
      "count": 25,
      "ratio": 0.005078204346942921
    },
    {
      "answer": "нужный evidence для temporal_retrieval извлекается из dwh.",
      "count": 25,
      "ratio": 0.005078204346942921
    }
  ]
}
```
