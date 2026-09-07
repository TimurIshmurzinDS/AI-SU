# AI-For-Energy Parser / Hydro Data Platform

## Production update: water sources, geography and ontology

Полный воспроизводимый запуск с 2023 года:

```powershell
.\.venv\Scripts\python.exe -m src.cli ingest-all --from-date 2023-01-01 --to-date 2026-09-03 --apply
```

Отдельные проверяемые этапы:

```powershell
.\.venv\Scripts\python.exe -m src.cli backfill-full --from-date 2023-01-01 --to-date 2026-09-03 --apply
.\.venv\Scripts\python.exe -m src.cli harvest-kazhydromet-water --product all --region all --start-date 2023-01-01 --end-date 2026-09-03 --limit 500 --parse
.\.venv\Scripts\python.exe -m src.hydrography.geonames_kazakhstan --apply
.\.venv\Scripts\python.exe -m src.hydrography.ili_balkhash --apply
```

`geonames_kazakhstan` загружает ежедневную страновую выгрузку GeoNames (CC BY),
сохраняет исходный ZIP и импортирует гидрографические feature codes `STM*`, `LK*`,
`RSV*`. Экспериментальный `osm_kazakhstan` не входит в production orchestration:
публичные Overpass-инстансы отклоняют национальный объём по rate limit/timeout.
`ili_balkhash` добавляет связи река→река/озеро, водохранилище→река и
ГЭС→водохранилище только вместе с source assertions.

Graph projection включает OWL/RDFS TBox: `HydrologicalFeature`, `WaterBody`,
`River`, `Lake`, `Reservoir`, `HydrologicalStation`, `HydropowerPlant`,
`EnergyAsset`, `Organization`, `Region`, `Country`, `Parameter` и
`ObservationSummary`. Свойства `FLOWS_INTO`, `TRIBUTARY_OF`, `LOCATED_ON`,
`LOCATED_IN`, `USES_RESERVOIR`, `OWNED_BY`, `OPERATED_BY`, `REGISTERED_TO` и
`OBSERVES` имеют формально описанные классы, а где однозначно — домены, диапазоны
и обратные отношения.

Числовые временные ряды хранятся в DWH, topology и summaries — в GraphDB;
Decision Agent объединяет оба слоя по сущностям и датам. Граф увеличивается за
счёт реальных наблюдений/provenance, не за счёт фиктивного копирования триплетов.

Parser — отдельный data-platform компонент AI-For-Energy. Он собирает файлы и
web-источники, сохраняет исходные артефакты, извлекает и валидирует факты,
строит canonical entities, загружает аналитическое представление в PostgreSQL
DWH и семантическое представление в GraphDB.

Этот проект является source of truth для данных. Основное приложение и QGIS
читают его результаты, но не должны менять parser datasets.

## Принципы

- **Traceability:** от DWH/graph entity можно вернуться к источнику и evidence.
- **Idempotency:** повторный запуск не должен бесконтрольно дублировать данные.
- **Bronze immutability:** скачанные и исторические raw assets не очищаются как
  временные файлы.
- **Validation before projection:** DWH/GraphDB получают проверенные canonical
  данные, а не произвольный parser output.
- **No invented geometry:** используются только реальные координаты/WKT.
- **Independent publication:** сбой QGIS refresh не делает parser run
  неуспешным.

## Pipeline

```text
local files / web sources / archives
              ↓
       discovery + ingestion
              ↓
        Bronze raw assets
              ↓
  extraction / tables / OCR / evidence
              ↓
       Silver normalized data
              ↓
  candidates → validation → canonical entities
              ├── PostgreSQL DWH :5433
              └── semantic + provenance RDF
                         ↓
                  GraphDB :7201 / hydro-kg
```

## Каталоги

| Путь | Назначение |
|---|---|
| `src/` | CLI, adapters, extraction, validation, canonical, DWH, graph |
| `src/dwh/` | PostgreSQL schema, loader, queries and diagnostics |
| `src/graph/` | RDF build, GraphDB client and diagnostics |
| `src/web/` | web discovery/harvesting/projection workflows |
| `src/backfill/` | контролируемое восстановление старых наборов |
| `config/` | declarative source/processing configuration |
| `storage/` | data lake и производственные результаты |
| `tests/` | unit/integration regression tests |
| `scripts/` | вспомогательные эксплуатационные команды |

`storage/`, ZIP/HTML downloads, exports и исторические данные — это data lake,
а не мусор. Не удаляйте их при очистке кода.

## Требования

- Python 3.11/3.12;
- Docker Desktop для PostgreSQL и GraphDB;
- Tesseract/OCR language data только для OCR workflows;
- GraphDB license, если его требует используемый image.

## Установка

Работайте из каталога parser и используйте его отдельную virtual environment:

```powershell
cd C:\Users\Timur\Desktop\AI-For-Energy\AI-For-Energy-parser
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-dwh.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-graph.txt
```

Скопируйте примеры настроек в локальный `.env` либо задайте environment
variables. `.env` и secrets не коммитятся.

```dotenv
DWH_DATABASE_URL=postgresql://hydro:hydro@localhost:5433/hydro_dwh
DWH_APPLICATION_NAME=hydro-data-platform
GRAPHDB_BASE_URL=http://localhost:7201
GRAPHDB_REPOSITORY=hydro-kg
GRAPHDB_REPOSITORY_URL=http://localhost:7201/repositories/hydro-kg
```

Проверяйте полный список фактических параметров командой `--help`; CLI активно
развивается, и это надёжнее копирования старых version notes.

## Data services

### PostgreSQL DWH

Текущая локальная конфигурация: `localhost:5433`, database `hydro_dwh`, user
`hydro`, container `hydro-data-platform-dwh`.

```powershell
docker compose -f docker-compose.dwh.yml up -d
.\.venv\Scripts\python.exe -m src.cli dwh-doctor
.\.venv\Scripts\python.exe -m src.cli dwh-stats
```

`dwh-init` создаёт/обновляет schema, а `dwh-load` проецирует canonical данные.
Не запускайте destructive database operations без отдельной проверенной задачи.

### GraphDB

Текущая локальная конфигурация: `http://localhost:7201`, repository `hydro-kg`,
container `hydro-data-platform-graphdb`.

```powershell
.\.venv\Scripts\python.exe -m src.cli graph-doctor
.\.venv\Scripts\python.exe -m src.cli graph-stats
```

`graph-init` подготавливает repository, `graph-build` создаёт локальные RDF
артефакты, `graph-load` публикует их. Сначала используйте doctor/preflight.
Не поднимайте второй GraphDB поверх существующего порта и не пересоздавайте
работающий container/volume ради диагностики.

## CLI

```powershell
.\.venv\Scripts\python.exe -m src.cli --help
.\.venv\Scripts\python.exe -m src.cli COMMAND --help
```

### Файлы и каталоги

```powershell
python -m src.cli inspect-file PATH
python -m src.cli ingest-file PATH
python -m src.cli parse-file PATH
python -m src.cli profile-file PATH
python -m src.cli process-file PATH
python -m src.cli ingest-folder PATH
```

Назначение этапов: inspect не изменяет состояние; ingest фиксирует asset в
Bronze; parse/profile извлекают структуру; process выполняет связанный pipeline.

### Web и Kazhydromet

Основные команды: `discover-url`, `harvest-url`, `web-sources`, `crawl-web`,
`harvest-web`, `discover-kazhydromet`, `harvest-kazhydromet`,
`build-kazhydromet-silver`, `web-pipeline-run`, `web-refresh`.

Сначала выполняйте discovery/preview, затем harvesting/apply. Соблюдайте
ограничения источников, timeouts и rate limits. Web asset остаётся связан с URL,
датой получения, checksum и evidence.

Дополнительные команды Kazhydromet water sources и curated Ili–Balkhash
hydroposts регистрируются в основном `src.cli`; их точные имена и flags видны в
`python -m src.cli --help`.

### OCR и evidence

```powershell
python -m src.cli ocr-doctor
python -m src.cli ocr-asset ASSET_ID
python -m src.cli inspect-extracted ASSET_ID
python -m src.cli inspect-evidence ASSET_ID
```

OCR нужен только когда text/table extraction недостаточен. Проверяйте языковые
пакеты и качество evidence перед canonical projection.

### Candidates, validation, canonical

```powershell
python -m src.cli build-candidates SOURCE_ID
python -m src.cli inspect-candidates SOURCE_ID
python -m src.cli validate-source SOURCE_ID
python -m src.cli inspect-validated SOURCE_ID
python -m src.cli build-canonical SOURCE_ID
python -m src.cli inspect-canonical SOURCE_ID
```

Доступны также asset-level варианты и inspectors для entities, relations и
assertions. Не обходите validation ради быстрой загрузки в DWH.

### DWH и GraphDB

```powershell
python -m src.cli dwh-doctor
python -m src.cli dwh-init
python -m src.cli dwh-load
python -m src.cli dwh-stats
python -m src.cli graph-doctor
python -m src.cli graph-build
python -m src.cli graph-init
python -m src.cli graph-load
python -m src.cli graph-stats
```

Команды `inspect-dwh`, `inspect-graphdb`, `graph-inspect-local` предназначены
для read-only диагностики результата.

## Production workflow

Перед production запуском:

```powershell
.\.venv\Scripts\python.exe -m src.cli production-check --strict
```

Затем изучите план без изменения данных:

```powershell
.\.venv\Scripts\python.exe -m src.cli production-run --help
.\.venv\Scripts\python.exe -m src.cli run-full --help
```

И только после успешного preflight запускайте нужный apply/production режим с
осознанными flags. `production-run` оркестрирует устойчивый производственный
цикл; `run-full` полезен для полного ручного pipeline; `scheduler-info`
показывает правила планирования.

### Backfill

`backfill` и `backfill-full` предназначены для контролируемой повторной
обработки существующих assets. Сначала изучите `--help`, сузьте source/date
scope и используйте dry-run/preview, если они доступны. Backfill не означает
удаление Bronze или исторических результатов.

### Cleanup production

`cleanup-production` — доменная команда со своими guard rails, а не общая
команда очистки диска. Всегда сначала смотрите её `--help` и dry-run. Никогда не
заменяйте её ручным рекурсивным удалением `storage/`.

## Связь с основным приложением и QGIS

Основной backend читает DWH и GraphDB для интерактивной карты. Read-only QGIS
snapshot обновляется из корня проекта:

```powershell
cd ..
.\scripts\refresh_qgis.ps1
```

QGIS refresh должен запускаться только после успешного parser run и быть
best-effort: его ошибка является warning для публикации, а не откатом parser
pipeline. Snapshot не является новой master-копией данных.

## Проверки

```powershell
cd C:\Users\Timur\Desktop\AI-For-Energy\AI-For-Energy-parser
.\.venv\Scripts\python.exe -m compileall -q src
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp .test-tmp
.\.venv\Scripts\python.exe -m src.cli production-check --strict
.\.venv\Scripts\python.exe -m src.cli dwh-doctor
.\.venv\Scripts\python.exe -m src.cli graph-doctor
```

Integration tests или commands с `apply/load/init` могут изменять внешние
сервисы; запускайте их только против ожидаемого local environment.

## Безопасность и сохранность данных

Запрещено для штатной разработки:

```text
docker compose down -v
docker volume rm ...
docker system prune --volumes
ручное рекурсивное удаление storage/
```

Не удаляйте:

- PostgreSQL volume `hydro_dwh_postgres_data`;
- GraphDB data volume;
- `storage/` и Bronze/raw assets;
- source ZIP, HTML, downloaded documents и исторические exports;
- provenance/evidence, даже если они не используются текущим UI.

Перед миграциями делайте database/volume backup и проверяйте target URL. Не
печатайте credentials, license content или `.env` в logs/context archives.

## Troubleshooting

**DWH doctor не подключается.** Проверьте `docker ps`, port `5433`, URL в
процессе parser и healthcheck контейнера. Не пересоздавайте volume.

**Graph doctor использует 7200.** В старом shell мог остаться неверный env или
старый default. Для текущей установки задайте `GRAPHDB_BASE_URL` и
`GRAPHDB_URL` как `http://localhost:7201`.

**Команда не принимает указанный flag.** Выполните `COMMAND --help`: старые
`README_V*.md` могли описывать промежуточную сигнатуру.

**OCR doctor сообщает missing language data.** Проверьте Tesseract executable,
`TESSDATA_PREFIX` и нужные traineddata; обычные text-based документы не требуют
OCR.

**Повторный run создаёт подозрительные дубликаты.** Остановите projection,
проверьте checksum/source identity, candidate keys и canonical resolution до
следующего `dwh-load`/`graph-load`.

## Поддержка документации

Этот README заменяет накопленные `README_V*.md`. При изменении CLI, storage
layout, портов, production workflow или модели данных обновляйте его в том же
изменении. Историю кода сохраняет Git; данные сохраняет data lake.
