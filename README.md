# AI-For-Energy

The Decision Agent includes a typed, bounded adaptive evidence-aware cross-store
retrieval layer for GraphDB and PostgreSQL DWH. Its requirements, route, evidence
coverage, epistemic labels and provenance are documented in
[`docs/adaptive_evidence_retrieval.md`](docs/adaptive_evidence_retrieval.md).

AI-For-Energy — локальная платформа данных и аналитики для энергетики и
гидрологии Казахстана. Она объединяет React-интерфейс, FastAPI, прикладную
PostgreSQL, отдельный parser/data platform с DWH и GraphDB, а также read-only
QGIS Server для публикации WMS.

Текущий рабочий домен приложения намеренно ограничен Иле–Балхашским бассейном.
Raw/bronze-источники могут содержать данные по всему Казахстану, но они не
публикуются в canonical, DWH views, GraphDB, GIS или RAG без детерминированного
source-backed доказательства принадлежности бассейну.

## Архитектура

```text
Browser :5173
  ├── React / Leaflet ──────────────── FastAPI :8000
  │      ├── APP DATA markers ──────────┼── PostgreSQL DWH :5433
  │      │                              └── GraphDB :7201 / hydro-kg
  │      └── QGIS WMS overlay ───────────── FastAPI read-only proxy
  │                                              ↓
  │                                         Nginx :8081
  │                                              ↓
  │                                  QGIS FastCGI :9993 (internal)
  └── account and application API ───── application PostgreSQL :5434

AI-For-Energy-parser/ → Bronze → Silver → candidates → canonical
                     → DWH → semantic/provenance graphs
```

Parser и его `storage/` являются источником истины. QGIS получает только
воспроизводимый GeoJSON snapshot через существующий backend map service и не
пишет в DWH или GraphDB.

> В старой конфигурации упоминался FastCGI `5555`. Закреплённый образ
> `qgis/qgis-server:3.44.14-noble` фактически запускает FastCGI на `9993`,
> поэтому текущий compose и Nginx используют этот внутренний порт.

## Состав репозитория

| Путь | Назначение |
|---|---|
| `frontend/` | React 19, TypeScript, Vite, Leaflet, ECharts |
| `backend/` | FastAPI, auth, analytics, ingestion, agent hub, GIS gateway |
| `AI-For-Energy-parser/` | ingestion/parsing, data lake, DWH и knowledge graph |
| `qgis/` | generated snapshots, PyQGIS builder и Nginx config |
| `scripts/` | экспорт и refresh QGIS, служебные workflows |
| `storage/` | исторические/операционные данные; не удалять как build artifact |

## Порты

| Сервис | Адрес |
|---|---|
| Frontend | `http://localhost:5173` |
| FastAPI / Swagger | `http://localhost:8000`, `/docs` |
| Application PostgreSQL | `localhost:5434`, DB/user `ai_energy` |
| Parser DWH | `localhost:5433`, DB `hydro_dwh`, user `hydro` |
| Parser GraphDB | `http://localhost:7201`, repository `hydro-kg` |
| QGIS HTTP gateway | `http://localhost:8081` |
| QGIS FastCGI | `9993`, только сеть Docker |

## Требования и быстрый старт

Нужны Windows PowerShell 5.1+, Python 3.11/3.12, Node.js/npm и Docker Desktop
с Compose v2.

```powershell
cd C:\Users\Timur\Desktop\AI-For-Energy
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements-all.txt
Copy-Item .env.example .env
```

Не коммитьте локальный `.env` и секреты. Основные GIS settings:

```dotenv
QGIS_WMS_INTERNAL_URL=http://localhost:8081/qgis-server/
QGIS_WMS_VERSION=1.3.0
GRAPHDB_URL=http://localhost:7201
GRAPHDB_REPOSITORY=hydro-kg
```

Application PostgreSQL использует внешний постоянный volume:

```powershell
cd AI-For-Energy-parser
docker compose -f docker-compose.dwh.yml up -d
docker compose -f docker-compose.graphdb.yml up -d
cd ..
docker volume create ai_energy_postgres_data
docker compose up -d
docker network create ai-energy-gis
docker compose -f docker-compose.qgis.yml up -d
```

Если volume или сеть уже существуют, повторно создавать их не требуется; Docker
сообщит об этом без потери данных. Backend:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.api:app --reload --host 127.0.0.1 --port 8000
curl.exe http://localhost:8000/api/health
```

Frontend:

```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```

Frontend использует `VITE_API_URL` (по умолчанию `http://localhost:8000`).
Прямые `VITE_QGIS_*` больше не нужны.

## Изоляция пользователей, пароль и LLM

Администраторы общеплатформенного расписания задаются отдельно от обычных
пользователей:

```dotenv
PLATFORM_ADMIN_EMAILS=admin@example.com
OLLAMA_BASE_URL=http://127.0.0.1:11434
```

Профили, настройки, зашифрованные API-ключи, LLM-предпочтения, чаты, отчёты и
ручные ingestion jobs фильтруются строго по `user_id`; `NULL` не означает общий
объект. Расписание, ручной production run и журнал запусков доступны только роли
`admin` или email из `PLATFORM_ADMIN_EMAILS`.

Пользователь сохраняет токены Anthropic/OpenAI в профиле, а в настройках выбирает
провайдера, принадлежащий ему credential и модель из живого каталога API. Ollama
читает локальный `/api/tags`. Секрет расшифровывается только сервером на время
вызова и никогда не возвращается браузеру. Пароль меняется через
`POST /api/auth/change-password` с обязательной проверкой текущего пароля.

LLM API: `GET/PUT /api/llm/preference`, `GET /api/llm/catalog`.
Каталог OpenAI отфильтрован до совместимых текстовых/рассуждающих моделей; для
старых Chat Completions моделей предусмотрена совместимость `max_tokens`.
Без внешнего API key остаются доступны карта, аналитика, GraphDB и QGIS; для
Decision Agent можно выбрать локальный Ollama. Первого администратора задайте
через `PLATFORM_ADMIN_EMAILS` в `.env`, затем зарегистрируйте пользователя с тем
же email обычным UI/API регистрации.

Проверка Decision Agent после входа: откройте Agent Workspace и задайте вопрос
«Какие гидроэнергетические и гидрологические объекты связаны с рекой Или?». Для
проверки scope запрос об Иртыше должен вернуть явный `out_of_scope`, без вызова
retrieval и LLM.

Для запросов по конкретному гидропосту GraphDB и PostgreSQL связываются по
стабильному `entity_id`. В `vw_hydropost_observations` поле `basin` содержит
человекочитаемый scope `Ili-Balkhash Basin`, а `basin_code` — исходный код
`BALHASH-ALAKOL`; фильтрация только по переведённому названию станции ненадёжна.

## Массовое обновление гидрологических данных

Новые временные archive/web ingestion-запросы ограничены тремя текущими
календарными годами и сегодняшним днём: на 2026-09-07 это
`2024-01-01..2026-09-07`. Application-facing представления используют окно
2024–2026. Старые локальные файлы, Raw/Bronze и общая DWH history сохраняются.
Повторный harvest пропускает уже известные URL до скачивания.

```powershell
cd AI-For-Energy-parser
.\.venv\Scripts\python.exe -m src.cli ingest-all --from-date 2024-01-01 --to-date 2026-09-07 --apply
.\.venv\Scripts\python.exe -m src.hydrology.ibb_temporal_pipeline --from-date 2024-01-01 --to-date 2026-09-07
```

План включает KEGOC, GEM/IHA, архив и водные разделы Казгидромета, GeoNames KZ,
реестр именованных рек/озёр/водохранилищ Казахстана и доказанную топологию
Или–Балхаш. Оригиналы сохраняются в Bronze/raw; повторные запуски используют
стабильные идентификаторы и checksum.

Онтология допускает `HydropowerPlant LOCATED_ON River|Lake|Reservoir`; конкретное
ребро публикуется только при наличии source assertion. Для `locatedOn`,
`registeredTo` и `observes` заданы формальные domain/range.

## GIS / QGIS Server

Карта сохраняет OSM, Satellite, Hybrid, поиск, категории DWH/GraphDB, карточку
объекта, координаты курсора EPSG:4326 и светлую/тёмную темы. Слои разделены:

В Energy Data Lake верхняя панель показывает отдельные Semantic и Provenance
счётчики и общий счётчик «Триплеты» (`knowledge_triples`, то есть их сумма).
Граф имеет два режима: «Весь граф» для общей топологии и «Один элемент» для
пошагового исследования. Двойной щелчок по узлу загружает его непосредственные
связи и позволяет раскрывать граф дальше, не возвращая все временные наблюдения
отдельными узлами. `ObservationSummary` сохраняются в GraphDB и учитываются в
счётчике триплетов, но исключены из обзорной визуализации. Для выбранного
гидропоста инспектор показывает application-facing ряд из PostgreSQL за текущее
трёхлетнее окно.

- **APP DATA** — интерактивные Leaflet markers из DWH/GraphDB;
- **QGIS LAYERS** — отдельный WMS overlay, список из реального
  `GetCapabilities`.

Порядок отрисовки: basemap → QGIS WMS → app markers → tooltips.
Подтверждённые отношения `feeds`/`connectedTo` с координатами обоих концов
публикуются отдельным линейным слоем `energy_network_links` и отображаются в
интерактивной карте. Схематические PDF-карты не выдаются за геодезические
трассы, а предполагаемые зоны обслуживания не смешиваются с фактами.

### Полное обновление публикации

```powershell
.\scripts\refresh_qgis.ps1
```

Workflow экспортирует реальные features, атомарно создаёт шесть точечных
EPSG:4326 GeoJSON FeatureCollection, доказательный линейный слой энергосвязей
и полигон границы бассейна из `mapshape`,
строит `qgis/projects/energy_kz.qgz` через PyQGIS,
обновляет только два QGIS-сервиса и проверяет HTTP/WMS. Пустые категории
остаются валидным GeoJSON и не превращаются в вымышленные слои. Координаты
всегда `[longitude, latitude]`.

На Windows workflow кратко останавливает только `qgis-server`, чтобы OGR не
блокировал атомарную замену bind-mounted GeoJSON; `finally`-guard восстанавливает
renderer даже при ошибке экспорта или сборки.

### Ручной запуск и диагностика

```powershell
docker compose -f docker-compose.qgis.yml config
docker compose -f docker-compose.qgis.yml up -d
docker exec ai-energy-qgis-nginx nginx -t
curl.exe http://localhost:8081/
curl.exe "http://localhost:8081/qgis-server/?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetCapabilities"
curl.exe http://localhost:8000/api/gis/qgis/status
curl.exe "http://localhost:8000/api/gis/qgis/wms?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetCapabilities"
```

Backend предоставляет:

- `GET /api/gis/qgis/status` — XML probe и опубликованные leaf layers;
- `GET /api/gis/qgis/wms` — публичный read-only binary proxy.

Proxy разрешает только `GetCapabilities`, `GetMap`, `GetFeatureInfo` и
`GetLegendGraphic`, отклоняет `MAP`, дубли управляющих параметров и чрезмерные
изображения. Browser credentials/cookies не пересылаются upstream. Подробнее:
`qgis/README.md`.

## Parser / data platform

Parser — самостоятельный вложенный проект с собственной средой:

```powershell
cd AI-For-Energy-parser
.\.venv\Scripts\python.exe -m src.cli --help
.\.venv\Scripts\python.exe -m src.cli production-check --strict
```

Полная инструкция: `AI-For-Energy-parser/README.md`.

## Основные API

| Endpoint | Назначение |
|---|---|
| `GET /api/health` | health приложения |
| `GET /api/analytics/map/features` | реальные map features |
| `GET /api/analytics/graph/entity` | сведения выбранного graph entity |
| `GET /api/analytics/graph/neighborhood` | ближайшие связи узла для пошагового раскрытия |
| `GET /api/analytics/graph/entity/observations` | временной ряд выбранного гидропоста из PostgreSQL |
| `GET /api/gis/qgis/status` | QGIS availability и published layers |
| `GET /api/gis/qgis/wms` | read-only WMS proxy |
| `/docs` | OpenAPI документация |

Остальные auth, profile, settings, ingestion и agent-hub endpoints доступны в
Swagger и модулях `backend/`.

## Проверки

```powershell
.\.venv\Scripts\python.exe -m compileall backend scripts\export_qgis_layers.py
.\.venv\Scripts\python.exe -m pytest backend\gis\test_qgis_service.py tests\test_export_qgis_layers.py -q -p no:cacheprovider --basetemp _pytest_gis_tmp
cd frontend
npm.cmd run build
```

WMS smoke test должен вернуть `200 image/png`:

```powershell
curl.exe -o NUL -w "%{http_code} %{content_type}" "http://localhost:8000/api/gis/qgis/wms?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetMap&LAYERS=hydropower&STYLES=&CRS=EPSG:3857&BBOX=8000000,5000000,9100000,6200000&WIDTH=512&HEIGHT=512&FORMAT=image/png&TRANSPARENT=TRUE"
```

## Безопасность данных

- Не выполнять `docker compose down -v`, `docker volume rm` или
  `docker system prune --volumes`.
- Не удалять volumes DWH, GraphDB и application PostgreSQL.
- Не считать `storage/`, parser datasets, source ZIP/HTML и исторические
  выгрузки временными файлами.
- Не писать из QGIS в базы: GIS snapshot — только публикационная копия.
- `energy_kz.qgz` сейчас полностью генерируется и игнорируется Git.
- Patch scripts, context dumps и `.bak/.backup` перед очисткой переносите с
  сохранением относительных путей в игнорируемый `.cleanup-backups/`; data lake
  и source artifacts в такую очистку не включаются.

## Troubleshooting

**`Empty reply from server` на 8081.** Проверьте `docker ps -a`, логи Nginx,
`nginx -t`, отсутствие BOM в `qgis/nginx/default.conf` и FastCGI `9993`.

**QGIS status OFFLINE.** Проверьте gateway `8081`, `GetCapabilities`, наличие
`energy_kz.qgz` и `QGIS_WMS_INTERNAL_URL` в процессе backend.

**В QGIS слой пуст.** Это нормально: шесть точечных тематических слоёв, граница
бассейна и энергосвязи публикуются всегда, но категории без подтверждённых
координат или отношений остаются пустыми.

**`npm.ps1` запрещён execution policy.** Используйте `npm.cmd`.

**Pytest не имеет доступа к Temp/cache.** Используйте локальный `--basetemp` и
`-p no:cacheprovider`.

## Документация

При изменении портов, запуска, env, API, структуры данных или GIS workflow
одновременно обновляйте этот README и профильный README компонента.
