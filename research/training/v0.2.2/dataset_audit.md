# SFT v0.2.2 dataset audit

Status: **PASS**

Train: 4838; validation: 40.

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
    "p50": 323,
    "p75": 337,
    "p90": 348,
    "p95": 356,
    "p99": 373,
    "max": 380
  },
  "input": {
    "p50": 210,
    "p75": 221,
    "p90": 228,
    "p95": 236,
    "p99": 241,
    "max": 256
  },
  "target": {
    "p50": 107,
    "p75": 118,
    "p90": 135,
    "p95": 139,
    "p99": 147,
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
  "normalized_example_duplicate_rows": 1029,
  "normalized_example_duplicate_rate": 0.21269119470855727,
  "unique_normalized_answers": 718,
  "dominant_answer": {
    "text": "нельзя считать отсутствие evidence нулевым значением.",
    "count": 120,
    "ratio": 0.024803637866887142
  },
  "dominant_answer_prefix": {
    "prefix": "нельзя считать отсутствие evidence нулевым значением.",
    "count": 120,
    "ratio": 0.024803637866887142
  },
  "top_answers": [
    {
      "answer": "нельзя считать отсутствие evidence нулевым значением.",
      "count": 120,
      "ratio": 0.024803637866887142
    },
    {
      "answer": "надёжный ответ невозможен без соответствующей provenance chain.",
      "count": 113,
      "ratio": 0.023356758991318727
    },
    {
      "answer": "следует получить недостающие evidence, а не угадывать ответ.",
      "count": 112,
      "ratio": 0.02315006200909467
    },
    {
      "answer": "ответ требует подтверждённых данных из указанных хранилищ.",
      "count": 106,
      "ratio": 0.021909880115750312
    },
    {
      "answer": "источник для проверяемого вывода сейчас не предоставлен.",
      "count": 106,
      "ratio": 0.021909880115750312
    },
    {
      "answer": "недостаточно предоставленных доказательств для подтверждённого ответа.",
      "count": 103,
      "ratio": 0.02128978916907813
    },
    {
      "answer": "требуемое утверждение не подтверждено доступным контекстом.",
      "count": 103,
      "ratio": 0.02128978916907813
    },
    {
      "answer": "без source-backed evidence этот вывод подтвердить нельзя.",
      "count": 102,
      "ratio": 0.02108309218685407
    },
    {
      "answer": "проверяемого источника для ответа в контексте нет.",
      "count": 102,
      "ratio": 0.02108309218685407
    },
    {
      "answer": "недостающий факт нельзя восстановить по сходству или близости.",
      "count": 100,
      "ratio": 0.02066969822240595
    },
    {
      "answer": "контекст не содержит достаточных оснований для этого утверждения.",
      "count": 93,
      "ratio": 0.019222819346837536
    },
    {
      "answer": "нет. объект исключён из application layer: out_of_scope.",
      "count": 93,
      "ratio": 0.019222819346837536
    },
    {
      "answer": "предоставленных evidence недостаточно; требуется дополнительное извлечение.",
      "count": 89,
      "ratio": 0.018396031417941296
    },
    {
      "answer": "eo evidence ограничено: derived_processing_not_run.",
      "count": 51,
      "ratio": 0.010541546093427036
    },
    {
      "answer": "подтверждён source-backed набор релевантных объектов; полный перечень сохранён в authoritative evidence.",
      "count": 44,
      "ratio": 0.009094667217858619
    },
    {
      "answer": "маршрут проверки provenance: dwh.",
      "count": 26,
      "ratio": 0.005374121537825548
    },
    {
      "answer": "source-backed подтверждение time_series_summary получено из kazhydromet.",
      "count": 26,
      "ratio": 0.005374121537825548
    },
    {
      "answer": "store plan для water_quality: dwh.",
      "count": 26,
      "ratio": 0.005374121537825548
    },
    {
      "answer": "проверка time_series_summary опирается на stores dwh.",
      "count": 25,
      "ratio": 0.005167424555601488
    },
    {
      "answer": "нужный evidence для temporal_retrieval извлекается из dwh.",
      "count": 25,
      "ratio": 0.005167424555601488
    }
  ]
}
```
