# Satellite Import V1 — техническая приёмка

Дата проверки: 2026-10-08
Рабочая копия: `C:\Users\Timur\Desktop\AI-For-Energy`
Ветка: `work/antigravity`
Исходный HEAD: `45440d4521269f56bf1f3cb99a3e1d43007df910`

## Итог

`Satellite Import V1` прошёл техническую приёмку. Подтверждены сохранённая реальная сцена Sentinel-2, V3-обработка, current/audit-фильтрация, CSV, EDA, карта, cached retry, идемпотентная публикация provenance и полный браузерный пользовательский путь. GraphDB теперь фактически опубликован только на loopback: `127.0.0.1:7201->7200/tcp`.
  
Независимая научная валидация результата не выполнялась и не заявляется. Статус остаётся `COMPUTED_UNVALIDATED`.

## Сохранность исходного состояния

До изменений сохранена восстанавливаемая ignored-копия незакоммиченного состояния:

- `.cleanup-backups/satellite-v1-acceptance-20261008/tracked-working-tree.patch`;
- `.cleanup-backups/satellite-v1-acceptance-20261008/untracked-sources.zip`.

Классификация рабочего дерева перед приёмкой:

- `PRE_EXISTING_UI`: layout, страницы, стили, локализация и изображение Dashboard;
- `SATELLITE_FEATURE`: EO backend/frontend, DWH schema, GraphDB publication и документация;
- `ACCEPTANCE_FIX`: current/history, CSV/EDA/map links, browser E2E, ошибки и retry;
- `UNRELATED`: более ранний общий отчёт проекта;
- `LOCAL_OR_SENSITIVE_ARTIFACT`: runtime DB, EO artifacts, GraphDB backup, логи и screenshots.

Runtime-данные, дампы, `.env`, credentials, auth state, cookies/JWT, большие растры, Raw/source archive и model weights в Git не включаются.

## Проверенный реальный результат

| Объект | Значение |
|---|---|
| Processing run | `eo-run-85792864b2ee848a1933123d` |
| Ingestion job | `70f5a8c4-be32-4dde-8e47-c9a411831f95` |
| Scene | `S2B_MSIL2A_20250516T053639_N0511_R005_T44TLN_20250516T074822` |
| Canonical entity | `https://aiforenergy.kz/id/entity/ent_915c347133995d788ac227c7036d722d` |
| AOI | `geom-3a981b89914b9a34de86` |
| Artifact | `eo-b8ef89d79ea6372780858c2e` |
| Method | `ndwi-b03-b08-v3` |
| Processing quality | `USABLE` |
| Scientific status | `COMPUTED_UNVALIDATED` |

Cached retry завершился как `ready / cache HIT / graph PUBLISHED`. Новый raster processing не выполнялся.

## GraphDB runtime и backup

Фактическая конфигурация после исправления:

- container: `hydro-data-platform-graphdb`;
- compose project/service: `ai-for-energy-parser / graphdb`;
- image: GraphDB `11.4.3`;
- binding: `127.0.0.1:7201->7200/tcp`;
- repository: `hydro-kg`;
- data volume: существующий `ai-for-energy-parser_hydro_graphdb_data`;
- endpoint: `http://127.0.0.1:7201/repositories/hydro-kg`.

Перед заменой контейнера выполнен штатный HTTP-export repository в N-Quads:

- backup: `.cleanup-backups/satellite-v1-acceptance-20261008/graphdb-pre-loopback/hydro_kg.nq`;
- размер: `5,378,170` bytes;
- SHA-256: `5dfe33b557fde03a072b3ac2dac569d0de5df19b02f0406317dec95f69ec1797`;
- repository config SHA-256: `08b4f826822247251c31f451b9ba8dae7dfe07594c9eaec33f021fdc988f5b03`;
- manifest: `.cleanup-backups/satellite-v1-acceptance-20261008/graphdb-pre-loopback/manifest.json`.

Rollback: создать/проверить repository `hydro-kg`, удалять statements только в рамках явного rollback, затем импортировать `hydro_kg.nq` как `application/n-quads`. Backup не пуст и находится в ignored-хранилище.

Проверка выполнена до замены, после замены, после отдельного restart GraphDB и после browser E2E. Итоговое состояние во всех пост-проверках одинаковое:

- provenance graph: `18,381` triples;
- semantic graph: `4,371` triples;
- web assertions: `29` triples;
- web relations: `26` triples;
- проверяемое EO-подмножество: `40` triples для 8 subjects;
- run → scene/entity/AOI/artifact и artifact → run: присутствуют;
- DWH: `2` processing runs, `10` observations, `5` current, `10` audit;
- active ingestion jobs: `0`.

Стартовый Windows-скрипт приведён к compose project `ai-for-energy-parser`, чтобы повторный запуск использовал тот же именованный volume.

## Current/history и неизменность артефактов

Исторический V2 сохранён только для аудита: `SUPERSEDED`, `SUPERSEDED_UNCALIBRATED`, `INVALIDATED_PROCESSING_PROFILE`, blocker `RADIOMETRY_PROFILE_MISSING`. Default consumers получают пять V3-записей. Полная история из десяти записей доступна только при явном `include_history=true` или через audit view.

Контрольные SHA-256 реального артефакта до и после GraphDB/browser-проверок совпали:

- vector: `b8ef89d79ea6372780858c2e9d3fc79325a734e57488f37ba4a19471d9444f79`;
- provenance: `405a5ab9804874cb0301b411dda0cb2be6c32304419fa3329c013aac73a5c1b7`;
- raster: `5bcc0af16fc1b2c3c74d3fbe42e9561033ba48a221a81508ae93efb9e3fb5887`.

## Автоматизированная браузерная приёмка

Добавлен воспроизводимый Playwright test, использующий установленный Chrome, штатную форму входа, настоящий frontend/backend, реальный DWH/GraphDB/EO catalog и изолированную временную auth-БД. Временная БД и synthetic upload удаляются в `finally`.

Повторный запуск:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\run_satellite_acceptance_e2e.ps1
```

Финальный результат: `1 passed (1.0m)`. Ignored output:

`.test-tmp/satellite-browser-acceptance/20261008-165925`

Проверены штатный UI login, Satellite scene metadata и V3 plan, cached retry, current/audit, реальный UI CSV download, EDA marker, map artifact layer, RU/KK/EN, layouts 1366/1920, table scroll, request/polling/retry errors и локальный blocked GeoTIFF upload. Fixture после теста удалён и не опубликован.

CSV содержит те же пять V3 observation IDs, run и method, без V2 и signed URLs. EDA отображает `water_area_valid_aoi_km2` одной реальной точкой на `2025-05-16` со значением `6.364805406734674`. Карта отображает связанный GeoJSON artifact, canonical entity и V3 scientific metadata.

Скриншоты `01`–`06` просмотрены агентом после финального прогона. EDA marker видим, EO layer карты видим, controls не обрезаны. Это automated/agent visual inspection, а не человеческая ручная приёмка; `HUMAN_VISUAL_REVIEW` поэтому не заявляется.

Новых Copernicus STAC/S3 обращений не наблюдалось. Основание: provider был явно отключён в E2E environment, использовался сохранённый `cache HIT`, browser request inventory не содержит CDSE/STAC/S3 hosts и `/imports/discover`, а DWH counts и SHA-256 артефактов до/после не изменились.

## Регрессия

Финальный уникальный итог: `173 passed / 0 failed / 0 skipped`.

- backend EO/GIS: `138 passed`, 33 dependency warnings;
- связанные ingestion/snapshot/source/EDA/map tests: `14 passed`, 3 warnings;
- parser EO catalog ingestion: `2 passed`;
- frontend Node tests: `18 passed`;
- Playwright E2E: `1 passed`;
- `npm.cmd run build`: PASS;
- `npm.cmd run lint`: exit 0, только существующие предупреждения общего UI;
- `git diff --check`: PASS, только уведомления о будущей нормализации line endings.

## Состав локального commit

UI redesign и Satellite Import пересекаются в `Analytics.tsx`, `Automation.tsx`, `EnergyDataLake.tsx`, `Map.tsx`, layout/styles и локализации. Поэтому фиксируется один честный integration commit с необходимым проверенным набором: EO backend/DWH/GraphDB, satellite frontend/API, связанный проверенный UI baseline, Dashboard asset, Playwright runner/spec, документация и startup GraphDB project fix.

Runtime artifacts, backups, browser output и посторонний общий отчёт проекта не входят. Финальный commit SHA сообщается снаружи этого commit, без amend. Push не выполняется.

## Ограничения после V1

- научный результат остаётся `COMPUTED_UNVALIDATED` до независимой валидации;
- другие спутники, SAFE ZIP, cancel UI, полное production hardening и новый EO research относятся к V2;
- динамическая QGIS-интеграция за пределами проверенного map artifact path не заявляется.

## Формальный статус

- `TECHNICAL_ACCEPTANCE: PASS`
- `GRAPHDB_RUNTIME_BINDING: LOOPBACK_CONFIRMED — 127.0.0.1:7201`
- `GRAPHDB_DATA_INTEGRITY: PASS`
- `GRAPH_PUBLICATION: PASS — PUBLISHED, 40 EO triples, idempotent cached retry`
- `CURRENT_DATA_FILTERING: PASS — 5 V3 current / 5 V2 audit-only`
- `AUTOMATED_BROWSER_ACCEPTANCE: PASS — Playwright, 1 passed`
- `HUMAN_VISUAL_REVIEW: NOT_PERFORMED — screenshots reviewed by agent; no human sign-off`
- `CSV_DOWNLOAD: PASS — 5 current V3 rows downloaded and parsed`
- `EDA_RENDERING: PASS — selected metric and real single-point canvas marker`
- `MAP_RENDERING: PASS — linked EO artifact layer rendered`
- `RU_KK_EN: PASS`
- `REGRESSION_TESTS: PASS — 173 passed / 0 failed / 0 skipped; build/lint/diff check pass`
- `NEW_COPERNICUS_CALLS: 0 OBSERVED — provider disabled + browser inventory + cache/count/hash evidence`
- `SCIENTIFIC_VALIDATION: COMPUTED_UNVALIDATED`
- `PUSH: NOT_PERFORMED`
- `REMAINING_BLOCKERS: NONE for technical V1; independent scientific validation and V2 scope remain`
