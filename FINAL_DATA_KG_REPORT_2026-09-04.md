# Итоговый отчёт по данным, Knowledge Graph и проекциям

Дата проверки: 2026-09-04. Временное окно для нового archive/web ingestion и application-facing temporal data: **2024-01-01 — 2026-12-31**.

## Безопасность данных и scope

- Повторный ingestion в финальной фазе не выполнялся.
- Raw/Bronze, исходные локальные файлы и общая DWH history не удалялись и не обрезались.
- Bronze вырос с 2 044 до 2 138 объектов и с 3 264 057 886 до 3 278 606 165 байт.
- Финальный dry-run basin cleanup: 248 → 248 canonical entities, 370 → 370 relations, удалять больше нечего.
- Nationwide GeoNames остаётся в Raw/Bronze, но не возвращён в application Canonical/GraphDB/GIS/RAG.
- Ранее выполненный cleanup имеет резервную копию: `.cleanup-backups/20260903T193632Z-ile-balkhash-scope`.

## Локальные источники

| Источник | Найдено | Статус | Результат |
|---|---:|---|---|
| `DataAugust.xlsx` | 182 592 строки, 1 лист | parsed/bronze/DWH | Общий energy master сохранён; application scope только доказанные basin entities. |
| `Hydropower.xlsx` | 6 772 строки, 1 лист | parsed/bronze/DWH | Числовые и source attributes сохранены. |
| `Dataframe1.csv` | 11 строк | parsed/bronze/DWH | GEM HPP identity/topology enrichment. |
| `Dataframe2.csv` | 11 строк | parsed/bronze/DWH | GEM research dates, owners/operators, rivers, coordinates. |
| `DataHydroEdition.csv` | 11 строк | parsed/bronze/DWH | Hydropower source edition сохранён. |
| `HydroPosts_IBB.zip` | 6 members | specialized import completed ранее | 104 станции, 4 624 observations: 2 044 discharge и 2 580 water level. |
| `Сводная (БИН, местоположение) (1) (1).xlsx` | 3 171 строк, 13 листов | parsed/bronze/DWH | 2 645 non-sensitive generic DWH rows; отдельная hydro-registry модель ниже. |
| PDF (6 файлов) | 6 документов | сохранены/обработаны | Два сканированных PDF (`8mz...`, `8y...`) не дали text/table; OCR недоступен без Tesseract, это не отмечено как успешное извлечение. |

Полная инвентаризация с checksum, профилями листов/колонок и Bronze lineage: `AI-For-Energy-parser/storage/orchestration/source_inventory/latest.json`.

## Сводная (БИН, местоположение)

- Asset: `asset_7655c542232d4c689870715ede2acfce`.
- SHA-256: `4ca29d8669b5997bd4165dbd3c1a18bf1ca1c0aa9cb58bd5e1e85765e7f4c95b`.
- 13 листов и 3 171 source rows распознаны.
- Лист `ЭПО` содержит 526 строк с ФИО/телефонами/e-mail. Он сохранён в Raw/extracted, но исключён из generic DWH и human graph: проверено `epo_rows = 0`.
- В generic `fact_source_tabular_record` загружено 2 645 безопасных строк этого файла.
- Specialized hydro registry: 22 scoped HPP/records, 22 contacts, 18 координат (4 отсутствуют в источнике), 233 quarterly generation facts, 19 workforce и 19 tariff records.
- Регионы: Jetisu 14, Almaty 7, Jambyl 1. Шесть записей имеют phone parsing warnings.
- Application RAG теперь видит только scoped views: `vw_hydro_registry_directory`, `vw_hydropower_generation_registry`, `vw_hydropower_workforce_registry`, `vw_hydropower_tariff_registry`; raw/general tables напрямую агенту не доступны.

## Web/archive ingestion status

| Источник | Результат |
|---|---|
| KEGOC | current ingestion и entity resolution SUCCESS |
| GEM Hydropower | current ingestion и entity resolution SUCCESS |
| IHA Outlook 2025 | current ingestion и entity resolution SUCCESS |
| GEM Wiki | harvest SUCCESS |
| Kazhydromet historical | 654 resources найдены; повторные Raw downloads не делались. Один legacy DWH fact сначала упал из-за отсутствующего foreign canonical entity, затем loader исправлен и asset успешно загружен с DWH-only entity. |
| Kazhydromet water | 253 обнаруженных/выбранных ресурса обработаны ранее в диапазоне 2024–2026. |
| GeoNames Kazakhstan | nationwide source сохранён, application projection очищена до basin scope. |
| Ili–Balkhash topology | source-backed topology applied. |

Исходный orchestration report сохраняет первоначальный сбой Kazhydromet и skipped publication; последующие GraphDB/QGIS rebuild и production-check выполнены отдельно и успешно.

## Temporal coverage

Counts — число импортированных DWH facts либо уникальных dated archive assets (для строк с префиксом `archive`). Старые archive assets отражены как retained и не переимпортировались.

| Источник / представление | Earliest | Latest | 2024 | 2025 | 2026 | Пропуски |
|---|---|---|---:|---:|---:|---|
| HydroPosts IBB observations | 2020-01-31 | 2022-12-31 | 0 | 0 | 0 | В source нет 2024–2026: отсутствуют все 36 месяцев/3 года. Вся реально доступная локальная история сохранена; application temporal view пуст. |
| Kazhydromet DWH observations | 2024-05-06 | 2026-08-25 | 68 | 1 795 | 1 063 | 2024-01..04, 2024-06..12; 2026-09..12. |
| KEGOC observations | 2026-01-01 | 2026-01-01 | 0 | 0 | 3 | 2024 и 2025 полностью; в 2026 только январская дата. Источник не является ежемесячным рядом. |
| Renewable registry generation (quarterly) | 2023-01-01 | 2026-03-31 | 78 | 75 | 19 | 2026-Q2, Q3, Q4; 2023 сохранён в general DWH, но application view ограничен 2024–2026. |
| archive: hydrology daily | 2025-03-01 | 2026-08-31 | 0 | 223 | 397 | 2024 весь год; 2025-01,02,06..12; 2026-01,02,09..12. |
| archive: mountain rivers | 2026-05-04 | 2026-09-03 | 0 | 0 | 170 | 2024–2025; 2026-01..04 и 10..12. |
| archive: surface water quality monthly | 2023-01-31 | 2026-07-31 | 24 | 24 | 15 | 2026-08..12; 24 pre-window records сохранены. |
| archive: surface water quality quarterly | 2023-03-31 | 2026-06-30 | 8 | 8 | 4 | 2026-Q3, Q4; 8 pre-window records сохранены. |

Полный machine-readable список всех месяцев/лет: `AI-For-Energy-parser/storage/orchestration/platform_audit/latest_after.json`.

## Canonical/DWH before → after

| Метрика | Before | After |
|---|---:|---:|
| Canonical entities | 139 | 248 |
| Canonical relations | 69 | 370 |
| Canonical assertions | 96 | 398 |
| Hydropower plants | 4 | 26 |
| Rivers | 17 | 76 |
| Lakes | 1 | 7 |
| Organizations | 3 | 21 |
| Parameters | 0 | 2 |
| DWH `dim_entity` | 1 112 | 5 483 |
| DWH `fact_observation` | 7 493 | 7 561 |
| DWH generic tabular records | отсутствовала | 192 042 |
| DWH scoped entities | 135 | 236 |

General DWH history сохранена. `vw_hydro_scope_observations` изменился с 4 624 до 0, потому что эти HydroPosts observations относятся к 2020–2022 и application view теперь намеренно ограничен 2024–2026.

## Knowledge Graph: исправленная модель

- Backend выдаёт отдельно `INSTANCE`, `ONTOLOGY_CLASS` и edges `INSTANCE_OF`, `SUBCLASS_OF`, `DOMAIN`.
- RDF predicates не становятся nodes: live smoke `predicate_nodes=0`.
- `River rdfs:subClassOf WaterBody`, `WaterBody rdfs:subClassOf HydrologicalFeature`; HPP наследует `EnergyAsset`.
- Human graph скрывает technical GEM unit rows, но сохраняет их в general storage/DWH.
- Station→water resolution использует source water name/code, а не близость координат.
- Добавлено 97 source-backed station→water relations и 132 station→parameter relations.
- Один видимый hydropost остался без domain relation: в источнике нет явного water object; фиктивная связь не создавалась.
- `Moynak hydroelectric plant` (физическая ГЭС) и `Moynak HPP` (operator organization) не слиты, потому что это разные типы; полное legal organization name сохранено alias/provenance. Technical `... - G...` unit nodes исключены из human graph.

### Connectivity before → after

| Метрика | Before | After |
|---|---:|---:|
| IRI triples | 264 | 617 |
| Nodes (classes + instances) | 145 | 240 |
| Instance-domain edges | 71 | 329 |
| Full connected components | 10 | 9 |
| Largest full component | 88 | 232 |
| Instance-domain components | 88 | 15 |
| Instance-domain isolated nodes | 87 | 1 |
| HydrologicalStation без domain relation | 87 | 1 |

Восемь remaining isolated full-graph nodes — ontology classes без instances в текущем basin scope (coal/nuclear/oil-gas/solar/wind и др.); frontend explorer их не показывает как domain objects.

### Relations before → after (Canonical)

- `LOCATED_ON`: 7 → 104 (+97 station→water).
- `OBSERVES`: 0 → 132.
- `LOCATED_IN`: 33 → 82.
- `REGISTERED_TO`: 0 → 22.
- `PART_OF`: 2 → 3.
- Existing source-backed `FLOWS_INTO`, `TRIBUTARY_OF`, `OWNED_BY`, `OPERATED_BY`, `USES_RESERVOIR` сохранены.

### Реальные path smoke tests

- `Шарын - уроч. Сарытогай --locatedOn--> Sharyn River --tributaryOf--> Ili River`.
- `Иле - аул Жидели --locatedOn--> Ili River --flowsInto--> Lake Balkhash`.
- `Талгар - г. Талгар --locatedOn--> Talgar River --tributaryOf--> Ili River`.
- `Moynak hydroelectric plant --locatedOn--> Sharyn River --tributaryOf--> Ili River`.
- `Moynak hydroelectric plant --usesReservoir--> Bestyubinsk Reservoir`.
- `Kapshagay hydroelectric plant --locatedOn--> Ili River` и `--ownedBy--> Samruk-Energo JSC`.

GraphDB projection: 2 116 semantic + 7 031 provenance triples. Backend ABox summary: 218 instances, 22 ontology classes, 329 domain relations. Explorer: 233 nodes, 555 edges.

## GIS/QGIS

| Layer | Before | After | Geometry |
|---|---:|---:|---:|
| HPP | 4 | 22 | 22 |
| Stations | 74 | 74 | 74 |
| Rivers | 3 | 20 | 20 |
| Lakes | 0 | 4 | 4 |
| Reservoirs | 0 | 1 | 1 |

Объекты без реальных source coordinates не публикуются на карте. QGIS project пересобран штатным workflow; gateway OK, GetCapabilities содержит 6 layers, GetMap вернул HTTP 200 `image/png` (7 091 bytes), backend QGIS status `available=true`.

## Проверки

- Parser pytest: **353 passed**.
- Backend/root pytest: **54 passed**.
- Frontend production build: SUCCESS; остаётся non-blocking Vite warning о JS chunk >500 kB.
- `production-check --strict`: **7 PASS, 0 WARN, 0 FAIL**.
- GraphDB explorer smoke: predicates-as-nodes = 0.
- Decision/RAG deterministic SQL smoke: generation counts 2024=78, 2025=75, 2026=19.
- Decision/GraphRAG smoke вернул source-backed путь Шарын → Sharyn River → Ili River.
- QGIS gateway, GetCapabilities, GetMap и backend status: PASS.

## Audit artifacts

- Platform before: `AI-For-Energy-parser/storage/orchestration/platform_audit/latest_before.json`
- Platform after: `AI-For-Energy-parser/storage/orchestration/platform_audit/latest_after.json`
- KG before: `storage/audits/kg_connectivity/latest_before.json`
- KG final: `storage/audits/kg_connectivity/latest_final.json`
- Source inventory: `AI-For-Energy-parser/storage/orchestration/source_inventory/latest.json`
- All-sources run: `AI-For-Energy-parser/storage/orchestration/all_sources/all_sources_20260904_003244_192478.json`
- DataInfoParse report: `AI-For-Energy-parser/storage/imports/datainfoparse/latest_report.json`

