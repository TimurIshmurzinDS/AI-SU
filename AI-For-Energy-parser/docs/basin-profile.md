# Повторный запуск водно-энергетического профиля Или–Балхаш

Профиль использует существующий `src.cli`, orchestration lock и SourceRegistry/AssetCatalog парсера. Каталог проекта `data/assessment_context/water_energy_pipeline_catalog.json` описывает23 ограниченных процесса; это не второй реестр источников. Географический scope — согласованный трансграничный бассейн и193 зоны, включая китайские верховья. Национальные Kazakhstan-clipped записи общего registry не заменяют эту границу.

Из корня проекта в PowerShell:

```powershell
Set-Location AI-For-Energy-parser
..\.venv\Scripts\python.exe -m src.cli basin-run --dry-run
..\.venv\Scripts\python.exe -m src.cli basin-run --source native_optical_supplement --apply
```

Для всего существующего каталога:

```powershell
..\.venv\Scripts\python.exe -m src.cli basin-run --apply
```

`--apply` разрешает объявленные стадии загрузки/импорта; сначала просмотрите план. Существующие acquire/normalize/ingest snapshots переиспользуются только при совпадении SHA. Audit и verify выполняются снова. Исторические receipts, объявленные в `preserve_paths`, сохраняются и восстанавливаются; свежие результаты находятся в отдельном run folder. Локальные DWH credentials должны поступать через обычную конфигурацию приложения, а не аргументы CLI или JSON каталога.

Результаты: `storage/orchestration/basin-runs/<run-id>/receipt.json`, журналы отдельных стадий и `storage/orchestration/basin-state.json`. Возобновление — повтор той же команды. Если SHA изменился или отсутствует immutable snapshot, автоматическая повторная массовая загрузка не считается допустимым восстановлением: стадия блокируется для отдельного versioned обновления.

## Что означает результат

- `REUSED_VERIFIED_SNAPSHOT` / `VERIFIED_CACHED`: локальные outputs совпали с SHA. Это не новая проверка состояния DWH.
- `SUCCEEDED` у DWH verify: выполнена фактическая проверка, предусмотренная конкретным verifier.
- `PARTIAL` и код возврата1: есть blocked/manual/failed stages. Это ожидаемо для общего каталога с ещё не автоматизированными стадиями; не выдавайте такой прогон за полное выполнение всех источников.
- `NOT_APPLICABLE`: стадия не нужна для данного процесса, например импорт визуального RGB как физического наблюдения.

GFM/GDO/HLS continuation используют фактический DWH readback через `verify_water_energy_dwh.py --folder ...`, даже если ingest переиспользован из cache. Native optical supplement — отдельные2 context rows для8 Landsat-пикселей с покрытием0,02921% одной зоны, а не замена старого300м среднего и не закрытие покрытия зоны.

## Явные ограничения текущего профиля

Большинство скриптов имеют `refresh_capability=fixed_snapshot`: повторяют проверенный исторический период, а не автоматически получают новые даты. MODIS ET2000–2025, snow2024, GFMJune2024, GDO2024, HLS/LandsatJune–September2024 не следует называть текущим мониторингом после повторного запуска.

Требуют отдельной работы:

- Казгидромет hydro: отдельный `verify_kazhydromet_hydro_archive.py --historical-registry ...` проверяет persisted facts/provenance без записей. Исторический registry восстановлен побайтово с исходным SHA; текущий mutable registry не подставляется вместо него. `--check-db` импортера выполняет записи в транзакции с rollback и не обозначен read-only проверкой.
- Scope: старый `verify_full_basin.py` содержит устаревшие ожидания26 ГЭС/3 китайских объектов; он не запускается как текущий acceptance verifier.
- JRC: CLI имеет `--months`, но записывает фиксированные исторические пути. Локальный manifest не доказывает импорт всех14 месяцев в DWH; существующий progress receipt охватывает10 месяцев. Автоматический общий ingest заблокирован до versioned adapter/readback.
- GEM: уже имеющийся вручную полученный snapshot доступен; получение нового provider-файла требует установленного пользовательского workflow. GloFAS, DAHITI, Hydroweb требуют учётного доступа; профиль не создаёт аккаунты.

## Следующий безопасный адаптер для новых периодов

Для CHIRPS добавлен отдельный параметризованный профиль в существующем parser CLI. Из каталога парсера:

```powershell
..\.venv\Scripts\python.exe -m src.cli basin-refresh --months 2024-01,2024-02
..\.venv\Scripts\python.exe -m src.cli basin-refresh --months 2024-01,2024-02 --apply
..\.venv\Scripts\python.exe -m src.cli basin-refresh --months 2024-01,2024-02 --apply --allow-download
```

Первый вызов строит план; второй использует только имеющийся cache; третий явно разрешает недостающие сетевые загрузки. Version directory зависит от периода, границы, зон и SHA kernel/mirror/base publication. Старые publication/pending и DWH не меняются; destination — `LOCAL_VERSIONED_PUBLICATION_NOT_DWH`. Это новый локальный результат для последующего typed import, а не автоматический новый DWH-период. Реальный успешный запуск подтверждается receipt конкретного прогона, не наличием команды в этой инструкции.

Существующий `scripts/build_basin_precipitation.py` также принимает `--geometry`, `--zones`, `--months` и `--output`. Предпочтителен основной `basin-refresh`, который использует проверенный USGS adapter и сохраняет versioned addition/merged publication.

Пример ручного kernel-вызова из корня проекта, только когда выбранный месяц опубликован поставщиком:

```powershell
.venv\Scripts\python.exe scripts/build_basin_precipitation.py --geometry data/assessment_context/ili_balkhash_connected_basin.geojson --zones output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson --months 2026-10 --output output/basin-coverage/chirps-refresh-2026-10/publication.json
```

Команда действительно обращается к публичным COG и записывает данные. Она не была выполнена при подготовке этого каталога. Сначала требуется проверка периода, provenance и покрытия; только затем отдельное нормализованное включение в существующую онтологию/DWH.

## Ограниченный повторный запрос Казгидромет hydro

Обёртка существующего Shiny-адаптера не меняет его закреплённый исторический скрипт. Она использует неизменяемый проверенный snapshot кодов66 станций и canonical IDs, повторно применяет существующий decoder, проверяет станцию/даты/SHA и пишет только в новый `storage/orchestration/hydro-refresh-runs/<version>`.

```powershell
..\.venv\Scripts\python.exe -m src.cli basin-hydro-refresh --start 2024-06-01 --end 2024-06-30 --station-code 14002 --output storage/orchestration/hydro-refresh-runs/june2024-post14002
```

По умолчанию это только план; реальный offline plan66 станций и встроенный CLI-план одного поста проверены. `--station-code` можно повторять для меньшего набора проверенных станций. `--apply` обрабатывает только имеющиеся SHA-verified ответы этого же периода; `--apply --allow-download` явно разрешает публичные Shiny-запросы и последующую нормализацию. Запись использует общий RunLock парсера. Период ограничен366 днями, будущие даты запрещены; длинную историю нужно запрашивать отдельными ограниченными пакетами. Существующая папка не может повторно использоваться с другим периодом/identity snapshot/версией адаптера. Иные байты не перезаписывают existing outputs; некорректные ответы сохраняются в quarantine и не становятся verified cache. Повторяющиеся ключи station/date/parameter блокируются для разбора, а не усредняются. Уровень сохраняется в сантиметрах от локального нуля поста; автоматического перевода в абсолютные отметки и DWH-импорта нет.

Live download проверен18ноября2026: пост14002, июнь2024 —30 значений уровня и30 расхода. Затем `--apply` без `--allow-download` повторил нормализацию из проверенного cache; SHA manifest остался идентичным. Доказательства: `storage/orchestration/hydro-refresh-runs/live-14002-june2024-v2/live-verification.json` и два отдельных `attempts/*.json`. Результат локальный, DWH не изменён.16 тестов обёртки и lazy CLI imports прошли.

Meteo-адаптер ещё содержит фиксированный request plan/end date и cache по station ID; повторный парсинг нового периода им не следует запускать до аналогичной versioned параметризации.


## CHIRPS monthly context in DWH

Run from `AI-For-Energy-parser`:

```powershell
..\.venv\Scripts\python.exe -m src.cli basin-run --source chirps_monthly --apply
```

The reviewed 45-month publication contains 193 L7 zones plus the whole basin. The loader imports 17,370 immutable zone context rows (monthly precipitation in mm and valid-area fraction) with 45 archived pixel-window documents. It preserves source hashes, native cell intersection areas, calendar periods, NULL values and coverage. These are gridded precipitation estimates, not runoff or point-gauge observations. All temporal CHIRPS rows have `display_on_map=false`; the existing precipitation panel serves the series. The 45 whole-basin aggregates remain in that existing publication, without a fabricated L7 reference.

Actual first run `basin-20261118T130401-b3c4f99e` inserted 17,370 rows; direct replay inserted zero. Built-in replay `basin-20261118T130437-79bfc8be` reused the immutable ingest snapshot and executed exact DWH verification again. `fact_observation` remained 8,283,390. Evidence is in `output/basin-coverage/continuation-20261118/chirps-context/`: payload, initial ingestion receipt, exact readback and separate replay receipt. This is ingestion of the reviewed snapshot; `basin-refresh` creates a separate local publication for new months and does not automatically import an unreviewed revision.


## Versioned daily meteorology refresh

```powershell
..\.venv\Scripts\python.exe -m src.cli basin-climate-refresh --start 2024-06-01 --end 2024-06-30 --station-code 4278020 --output storage/orchestration/climate-refresh-runs/new-version
```

Default is a plan. Add `--apply --allow-download` to acquire a bounded official export; `--apply` alone requires the verified local raw cache. Add `--load-dwh` for a rollback trial, immutable typed import and fresh read-only exact document/fact/provenance verification. A period is at most 366 days, ends no later than today, and station codes must belong to the reviewed 38-station inventory. These daily records remain separate from historical climate statistics with NULL dates.

Actual June 2024 trial for station 4278020 downloaded one 8,743-byte workbook. Final version `live-4278020-june2024-v3` contains 30 days and 587 numeric measurements. All 587 facts already existed: they remained unchanged; one new document and 587 source proofs were added. Replay added zero facts/proofs. Plain finite decimal formatting differences (for example `7.0` versus `7`, including edge whitespace) preserve the original canonical metadata; the new exact raw token is retained in provenance, CSV and the hashed workbook. Changed values, flags or other metadata fail closed. Earlier failed trial receipts remain for audit.

Fresh readback and historical snapshot verification passed: 7,221,974 original daily facts/proofs, 38 original documents and the separate 1,049 historical statistics remain intact. Per-attempt receipts and copied verification results are under `storage/orchestration/climate-refresh-runs/live-4278020-june2024-v3/`; original historical receipts were restored unchanged.


## Versioned MODIS ET and snow refresh

```powershell
..\.venv\Scripts\python.exe -m src.cli basin-modis-refresh --dataset et --year 2024 --output storage/orchestration/modis-refresh-runs/new-et-version --apply --load-dwh
..\.venv\Scripts\python.exe -m src.cli basin-modis-refresh --dataset snow --year 2024 --output storage/orchestration/modis-refresh-runs/new-snow-version --apply --load-dwh
```

Without `--apply`, these commands only plan. Existing reviewed ET years 2000–2025 and snow 2024 adopt the exact original requested-year asset IDs and payload; they do not rebuild or duplicate historical rasters. A different completed year requires explicit `--allow-download`, a new output namespace and successful native source/catalog/period/tile checks. New-year context remains hidden in the generic map until an explicit temporal display policy is chosen. ET is terrestrial modeled evapotranspiration, not lake evaporation. The partial year 2000 retains its actual source period and `mm/source_period` units. Snow remains eight-day maximum extent with valid-land/cloud/lake distinctions; it is not SWE or mean daily cover.

Verified cached ET 2024: 9 native source hashes, 772 context rows and one document. Verified snow 2024: 276 native source hashes, 46 composites plus annual summary, 35,898 context rows and 47 documents. Exact DWH readback and separate-process replay passed with zero inserted rows, without network acquisition; station fact count remained 8,283,390. Receipts are in `storage/orchestration/modis-refresh-runs/{et,snow}-2024-verified-v1/attempts/`. Tests validate the annual/partial-period semantics, calendar, source-period conflicts and unchanged QA kernels. New-year network acquisition is implemented but not claimed tested by these cached-year runs.

## Kazakhstan-only Balkhash–Alakol scope

The preceding default commands retain their historical transboundary scope. For the reviewed Kazakhstan-only management basin, explicitly pass `--scope-manifest data/assessment_context/balkhash-alakol-kz-scope.json` to `basin-modis-refresh`, `basin-climate-refresh`, or `basin-gfm-refresh`. This manifest contains 218 analysis zones, including one explicitly named management residual; the residual is not a HydroBASINS feature. Relative scope paths resolve from the project root, including when the CLI is launched from the parser directory.

Scoped MODIS cached 2024 execution and fresh-process replay verified 872 ET rows / one document and 40,548 snow rows / 47 documents, with zero inserts and the unchanged 9,302,194 observation count. Receipts are under `storage/orchestration/modis-refresh-runs/balkhash-alakol-kz-{et,snow}2024-v1/attempts/`. The complete scoped MODIS publication covers ET 2000–2025 and snow 2024; cached refresh selects the requested year without copying all history.

Scoped meteorology selects 42 source-resolved stations inside the reviewed boundary. The original 38 retain their existing canonical observation and entity metadata; four additions use the new scope. Mixed selections execute separate immutable archive groups, preventing boundary metadata from being reassigned to existing facts. The map entry Usharal remains unresolved to an official daily archive code and is not silently included. A verified command is:

```powershell
..\.venv\Scripts\python.exe -m src.cli basin-climate-refresh --start 2024-06-01 --end 2024-06-30 --station-code 4568210 --output storage/orchestration/climate-refresh-runs/balkhash-alakol-kz-4568210-june2024-v2 --scope-manifest data/assessment_context/balkhash-alakol-kz-scope.json --apply --load-dwh
```

This command replays the verified local cache. Initial acquisition additionally used `--allow-download`. The 30-day export contains 608 existing numeric observations: initial import added one source document and 608 proofs, and the separate full parser replay added zero facts/proofs. Exact readback passed. Both receipts remain under that version's `attempts/`. The earlier `v1` plan correctly rejected replay after a shared adapter fingerprint changed during development; its original receipts are preserved, and it is not represented as a successful full parser replay.
