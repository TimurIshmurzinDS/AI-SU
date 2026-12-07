# Техническая спецификация платформы AI-SU Kazakhstan

**Документ:** Техническая спецификация (архитектура, данные, схемы, алгоритмы, ML-модели, API и эксплуатация)  
**Версия платформы:** `2026.12` (Backend FastAPI `0.2.0`, Frontend React `19.2.8` / Vite `8.2.0`, DWH PostgreSQL `16`, App DB PostgreSQL `17`, Ontotext GraphDB `11.4.3`)  
**Репозиторий кода:** `https://github.com/TimurIshmurzinDS/AI-SU`  
**Репозиторий данных и контейнеров:** `https://huggingface.co/datasets/TimurIshmurzinDS/AI-Su-dataset`  
**Локальный LLM-адаптер:** `https://huggingface.co/TimurIshmurzinDS/AI-Su-model-8b`

---

## Содержание

1. [Общая системная архитектура и технологический стек](#1-общая-системная-архитектура-и-технологический-стек)
2. [Архитектура данных, ETL-пайплайны и схемы хранилищ](#2-архитектура-данных-etl-пайплайны-и-схемы-хранилищ)
3. [Вычислительный движок гидроэнергетического потенциала (T1–T4) и оптимизации](#3-вычислительный-движок-гидроэнергетического-потенциала-t1t4-и-оптимизации)
4. [Система ML/DL-прогнозирования погоды и рисков (Hybrid Weather Fusion v4.0)](#4-система-mldl-прогнозирования-погоды-и-рисков-hybrid-weather-fusion-v40)
5. [Архитектура ИИ-агентов (Decision Agent и Data Digest)](#5-архитектура-ии-агентов-decision-agent-и-data-digest)
6. [Спецификация REST API, безопасность и эксплуатация](#6-спецификация-rest-api-безопасность-и-эксплуатация)

---

## 1. Общая системная архитектура и технологический стек

### 1.1. Системная архитектура

```mermaid
flowchart TD
    UI["Frontend SPA (React 19.2 + TypeScript 6 + Vite 8)"] -->|"REST JSON / PNG Tiles / Cookies"| API["FastAPI 0.2.0 (Uvicorn, port 8000)"]

    subgraph CoreBackend["Backend Modules (backend/)"]
        AUTH["Auth & Security (JWT + Argon2 + Fernet)"]
        ANL["Analytics, Hydropower T1-T4 & Optimizer (SciPy SLSQP/HiGHS)"]
        WTH["Weather Tile Server, Hybrid Fusion v4.0 & Official Reconciler"]
        EO["EO / Satellite Ingestion & QGIS WMS Proxy"]
        AG["Agent Hub (Decision Agent, Data Digest, 18 Tools, CRAG, Numeric Firewall)"]
        SCH["APScheduler Automation"]
    end

    API --> AUTH
    API --> ANL
    API --> WTH
    API --> EO
    API --> AG
    API --> SCH

    AUTH --> APPDB[("App PostgreSQL 17 (ai_energy:5434)")]
    AG --> APPDB
    ANL --> DWH[("DWH PostgreSQL 16 + PostGIS (hydro_dwh:5433)")]
    WTH --> DWH
    AG --> DWH
    ANL --> KG[("Ontotext GraphDB 11.4.3 (hydro-kg:7201)")]
    AG --> KG
    EO --> QGIS["QGIS Server 3.44.14 + Nginx (8081)"]
    WTH --> FS[("COG Forecast Store & 76 ML Models")]
    ANL --> MARTS[("Gold Parquet Marts & GeoJSON Context")]
    AG --> LLM_CLOUD["Cloud LLM (Anthropic Claude)"]
    AG --> LLM_LOC["AI-SU Local API (Qwen3-8B + LoRA v0.3.0, port 8010)"]

    EXT["External Feeds: Open-Meteo IFS/GFS/ICON, WMO METAR, Copernicus CDSE, Kazhydromet"] -->|"ETL / Reconciler"| WTH
    EXT -->|"Parser ETL (AI-For-Energy-parser)"| DWH
    EXT -->|"Parser KG Publisher"| KG
```

### 1.2. Технологический стек (проверенные версии)

| Слой | Компоненты и точные версии (из `frontend/package.json`, `requirements-all.txt`, `Dockerfile`, `docker-compose.yml`) |
|---|---|
| **Frontend** | `react ^19.2.8`, `react-dom ^19.2.8`, `typescript ~6.0.2`, `vite ^8.2.0`, `@vitejs/plugin-react ^6.0.4`, `react-router-dom ^7.18.2`, `echarts ^5.6.0`, `recharts ^3.10.1`, `leaflet ^1.9.4`, `i18next ^26.3.6`, `react-i18next ^17.0.11`, `lucide-react ^1.32.0`, `oxlint ^1.75.0`, `@playwright/test ^1.64.0` |
| **Backend & API** | Python `3.12` (`python:3.12-slim-bookworm`), `fastapi`, `uvicorn[standard]`, `SQLAlchemy >= 2.0`, `psycopg[binary] >= 3.1`, `pydantic >= 2`, `pydantic-settings`, `PyJWT >= 2.8`, `pwdlib[argon2] >= 0.2`, `cryptography` (Fernet), `APScheduler >= 3.10,<4`, `httpx >= 0.27`, `requests >= 2.31`, `boto3 >= 1.34,<2` |
| **Научные вычисления и ML/DL** | `numpy >= 1.24`, `pandas`, `scipy` (`SLSQP`, `milp`/HiGHS), `scikit-learn >= 1.3`, `pyarrow`, `torch` (CPU wheel в `Dockerfile`), `catboost`, `lightgbm`, `xgboost` |
| **ГИС и ДЗЗ** | `geopandas`, `shapely >= 2.0`, `pyproj >= 3.5`, `fiona`, `rasterio >= 1.4,<2`, `Pillow >= 10,<13`, `qgis/qgis-server:3.44.14-noble`, `nginx:1.27-alpine` |
| **Хранилища и граф знаний** | `postgres:17-bookworm` (App DB), `postgres:16-bookworm` (DWH + PostGIS), `ontotext/graphdb:11.4.3` (RDF/SPARQL), `rdflib` |
| **LLM-интеграция** | `anthropic` (Claude Sonnet `claude-sonnet-4-6`), `huggingface-hub >= 0.27`, опциональный `Dockerfile.local-model` (`ai-su-local:local`, CUDA 12 GB VRAM, `Qwen3-8B` + LoRA `TimurIshmurzinDS/AI-Su-model-8b`) |
| **Инфраструктура** | Docker Compose v2, `cloudflare/cloudflared:2026.10.0` (опциональный профиль `cloudflare`), `scripts/quick_deploy.sh` / `scripts/quick_deploy.ps1` |

### 1.3. Структура репозитория

```text
AI-SU/
├── backend/                          # FastAPI-приложение и сервисы
│   ├── api.py                        # Точка входа FastAPI, middleware (CORS, GZip, Security Headers), роутеры, SPA-отдача
│   ├── ai_su_local_api.py            # Локальный инференс-сервер AI-SU Local (порт 8010, /health, /v1/generate)
│   ├── auth/                         # JWT, Argon2, регистрация, авто-admin, SMTP/локальный сброс пароля
│   ├── analytics/                    # DWH-каталог, EDA, карта v2, hydropower_potential.py, hydropower_optimizer.py
│   ├── weather/                      # COG-тайлы, векторы ветра, ai_su_ml.py (v4.0), official_reconciler.py
│   ├── agent_hub/                    # Decision Agent, Data Digest, 18 инструментов, CRAG, Numeric Firewall, планировщик
│   ├── eo/                           # Спутниковый ДЗЗ, STAC/CDSE импорт, NDWI, анализ площади открытой воды
│   ├── gis/                          # Прокси QGIS WMS и границы бассейнов/областей РК
│   ├── graph/                        # GraphDBClient (SPARQL с обходом локального прокси)
│   ├── credentials/, integrations/, llm/, profile/, settings/, ingestion/, database/
├── frontend/                         # React 19 + TypeScript 6 + Vite 8 SPA
│   └── src/
│       ├── pages/                    # Dashboard, EnergyDataLake, Map, AgentWorkspace, Reports, Analytics, Automation, Settings, Profile, About
│       ├── features/                 # analytics/ (HydropowerPotentialWorkbench, WeatherMlAnalyticsPanel), map/, weather/, agent/
│       ├── api/                      # Типизированные REST-клиенты
│       └── utils/                    # formatters.ts (WMO-вероятности, склонения), stationNormalizer.ts
├── AI-For-Energy-parser/             # ETL-парсеры, DDL-схема DWH (src/dwh/), онтология KG (src/graph/), оркестрация
├── scripts/                          # Деплой (quick_deploy.*, up.*), синхронизация погоды/ГЭС, аудит DQ, загрузка HF
├── docs/                             # Руководство пользователя, техспецификация, гайд по формулам ГЭС, IEEE-статья
├── tests/                            # Интеграционные тесты пайплайнов и контрактов данных
├── Dockerfile, Dockerfile.local-model, docker-compose.yml, requirements-all.txt
```

---

## 2. Архитектура данных, ETL-пайплайны и схемы хранилищ

### 2.1. Источники данных и разделение кода/данных

Платформа строго разделена на **репозиторий кода (GitHub)** и **репозиторий данных/контейнеров (Hugging Face `TimurIshmurzinDS/AI-Su-dataset`)**. В Docker-контейнер данные монтируются через `AI_SU_DATASET_ROOT` (`./dataset` по умолчанию):

| Контур данных | Первичные источники | Формат и расположение в HF-пакете | Объём в снимке `2026.12` |
|---|---|---|---|
| **Аналитический DWH (`hydro_dwh`)** | Архивы РГП «Казгидромет» (гидропосты, климат 2000–2025), реестры ГЭС Минэнерго/КЕГОК, HydroSHEDS/HydroRIVERS/HydroLAKES, WorldPop, JRC Global Surface Water, MODIS | `deployment_snapshot/hydro_dwh.dump` (PostgreSQL custom dump) | **84 таблицы, 46 представлений, 20 248 781 строка** (1,07 ГБ) |
| **Семантический граф знаний (`hydro-kg`)** | Каноническая проекция сущностей, гидрологической топологии и метаданных происхождения PROV-O | `deployment_snapshot/hydro_kg.nq` + `repository-config.ttl` | **554 249 триплетов**, 4 именованных графа, 465 сущностей, 820 связей (151 МБ) |
| **ML-модели погоды (`v4.0`)** | Исторические суточные ряды Казгидромета + Meteostat + NASA POWER (2015–2026, 1 046 925 строк, 139 станций) | `weather_ml/models/` (`.cbm`, `.txt`, `.json`, `.pt`) | **76 обученных моделей** (67 базовых + 9 CQR квантильных), 350,8 МБ |
| **Оперативные растры погоды** | Open-Meteo (`ECMWF IFS`, `NOAA GFS`, `DWD ICON`) + инференс `AI-SU v4.0` + `WMO METAR` | `forecast/` (0,25° COG GeoTIFF + JSON-векторы ветра) | **2 001 файл** (10 переменных × 6-ч шаг × 7 дней), 968 МБ |
| **Gold Parquet-витрины и контекст** | Детерминированный аудит `scripts/run_dwh_data_cleaning_and_audit.py` и инженерные реестры ГЭС | `dwh_marts/`, `data_context/`, `hydropower_potential/`, `qgis/` | 9 Gold Parquet-витрин + DQ-аудит (`PASSED`), GeoJSON HydroRIVERS/HydroLAKES, проект `energy_kz.qgz` |

### 2.2. Политика гигиены данных и ETL-пайплайны

1. **Пропуски не заменяются нулями:** адаптеры парсера (`AI-For-Energy-parser/src/facts/adapters/`) и витрины DWH сохраняют отсутствующие измерения как `NULL`; в ML-инференсе используется явная маска признаков, в UI — отображение `—`.
2. **Каноническая нормализация и дедупликация:** единый идентификатор сущности `entity_id` (`dim_entity`) и таблица псевдонимов (`bridge_entity_alias`); на фронтенде модуль `frontend/src/utils/stationNormalizer.ts` устраняет артефакты кодировки, латинские опечатки и устаревшие суффиксы для всех 119 метеостанций.
3. **Единая система координат:** все векторные и растровые пространственные объекты хранятся и публикуются в `EPSG:4326` (WGS 84); тайлы погоды проецируются в Web Mercator (`EPSG:3857`) на лету с сохранением прозрачности `nodata`.
4. **Автоматический контроль качества (`scripts/run_dwh_data_cleaning_and_audit.py`):** проверяет 6 инвариантов (полноту, физические диапазоны, отсутствие дубликатов, целостность связей) и фиксирует протокол в `fact_dwh_data_quality_audit` и `vw_dwh_data_quality_latest`.

### 2.3. Схемы реляционных баз данных

#### А. База данных приложения (`ai_energy`, PostgreSQL 17, `backend/**/models.py`)

| Таблица | Файл модели | Ключевые колонки и типы | Назначение |
|---|---|---|---|
| `users` | `backend/auth/models.py` | `id` (PK), `email` (unique, 320), `full_name`, `password_hash` (Argon2, 255), `role` (`admin`/`user`), `is_active`, `created_at`, `updated_at` | Учётные записи и RBAC |
| `password_reset_tokens` | `backend/auth/models.py` | `id` (PK), `user_id` (FK `users.id` CASCADE), `token_hash` (SHA-256, 64, unique), `expires_at`, `used_at`, `created_at` | Одноразовые токены сброса пароля |
| `credentials` | `backend/credentials/models.py` | `id` (PK), `user_id` (FK), `provider`, `name`, `encrypted_secret` (Fernet), `masked_value`, `created_at`, `updated_at` | Зашифрованные пользовательские API-ключи |
| `integrations` | `backend/integrations/models.py` | `id` (PK), `user_id` (FK), `provider`, `status`, `external_account_id`, `metadata_json`, `created_at`, `updated_at` | Статусы внешних интеграций |
| `user_llm_preferences` | `backend/llm/models.py` | `id` (PK), `user_id` (FK), `provider`, `model`, `credential_id` (FK nullable), `created_at`, `updated_at` | Выбор LLM-провайдера пользователя |
| `user_profiles` | `backend/profile/models.py` | `id` (PK), `user_id` (FK), `organization`, `position`, `phone`, `updated_at` | Профильные реквизиты |
| `user_settings` | `backend/settings/models.py` | `id` (PK), `user_id` (FK), `language` (`ru`/`kk`/`en`), `theme`, `critical_alerts`, `ai_agent_events`, `analytics_visuals` (JSONB) | Персональные настройки и сохранённые графики |
| `agent_threads`, `agent_reports`, `automation_schedules`, `automation_runs` | `backend/agent_hub/storage.py` | `id` (PK), `user_id`, `title`, `report_type`, `content_json`, `generated_at`, `cron/interval` | Чаты, независимая библиотека отчётов, расписания и журнал запусков |

#### Б. Аналитическое хранилище DWH (`hydro_dwh`, PostgreSQL 16 + PostGIS, `AI-For-Energy-parser/src/dwh/`)

Основные группы таблиц (из 84 таблиц и 46 представлений живого DWH):

| Группа | Таблицы (`CREATE TABLE`) | Ключевые аналитические представления (`VIEW`) |
|---|---|---|
| **Справочники и каноника** | `dim_source`, `dim_region`, `dim_document`, `dim_entity`, `bridge_entity_alias`, `dim_parameter`, `dim_water_basin`, `dwh_load_log` | `vw_source_tabular_inventory`, `vw_ile_balkhash_source_records` |
| **Гидрология и качество воды** | `dim_hydrological_station`, `fact_observation`, `fact_provenance`, `fact_water_quality_summary`, `fact_water_quality_provenance`, `fact_basin_climate_hydrology_normals` | `vw_hydrological_station_map`, `vw_hydropost_observations`, `vw_hydro_scope_observations` |
| **Гидроэнергетика и паспорта ГЭС** | `dim_energy_facility`, `dim_energy_unit`, `bridge_energy_relation`, `bridge_hpp_hydrology_station`, `dim_hpp_engineering_passport`, `dim_reservoir_bathymetry_curve`, `fact_hydropower_generation_quarterly`, `fact_hydropower_tariff`, `fact_hydropower_workforce` | `vw_energy_map_points`, `vw_hydropower_topology`, `vw_hpp_hydrology_closure`, `vw_hpp_hydrology_quarterly_association`, `vw_hpp_full_digital_twin` |
| **Расчёты гидропотенциала и оптимизации** | `fact_hydropower_potential_assessment`, `fact_hydropower_forecast_daily`, `fact_reservoir_optimization_run`, `fact_reservoir_optimization_monthly`, `fact_basin_milp_portfolio`, `fact_dwh_data_quality_audit` | `vw_latest_hydropower_potential`, `vw_water_energy_optimization_summary`, `vw_dwh_data_quality_latest` |
| **Гидрография и ДЗЗ (EO)** | `dim_hydro_reference_feature`, `bridge_hydro_feature_basin`, `bridge_hydro_feature_entity`, `fact_hydro_reach_edge`, `eo_scene`, `eo_processing_run`, `eo_source_asset`, `eo_derived_artifact`, `fact_eo_observation` | `vw_kz_reference_hydrography`, `vw_kz_hydro_entity_coverage`, `vw_eo_water_observations`, `vw_eo_entity_timeline`, `vw_satellite_products` |
| **Прогнозы погоды и ML v4.0** | `dim_forecast_model`, `dim_forecast_variable`, `fact_forecast_run`, `fact_forecast_artifact`, `dim_weather_ml_station`, `fact_weather_ml_daily_observation`, `fact_weather_ml_forecast_daily`, `fact_weather_ml_benchmark_metric` | `vw_forecast_run_capabilities`, `vw_latest_forecast_runs`, `vw_latest_weather_ml_forecasts`, `vw_weather_ml_active_alerts` |

```mermaid
erDiagram
    dim_entity ||--o{ bridge_entity_alias : "has_alias"
    dim_entity ||--o{ fact_observation : "measured_at"
    dim_parameter ||--o{ fact_observation : "defines_metric"
    dim_source ||--o{ fact_provenance : "attests"
    dim_water_basin ||--o{ bridge_hydro_feature_basin : "contains"
    dim_hydro_reference_feature ||--o{ bridge_hydro_feature_basin : "mapped_to"
    dim_energy_facility ||--o{ dim_hpp_engineering_passport : "passport"
    dim_energy_facility ||--o{ fact_hydropower_potential_assessment : "assessed_t1_t4"
    dim_energy_facility ||--o{ bridge_hpp_hydrology_station : "linked_gauge"
    dim_weather_ml_station ||--o{ fact_weather_ml_forecast_daily : "ml_forecast"
    dim_forecast_model ||--o{ fact_forecast_run : "executes"
    fact_forecast_run ||--o{ fact_forecast_artifact : "publishes_cog"
```

### 2.4. Схема графа знаний (Ontotext GraphDB 11.4.3, репозиторий `hydro-kg`)

- **Пространства имён (`AI-For-Energy-parser/src/graph/vocab.py`):**
  - Онтология: `https://aiforenergy.kz/ontology/` (`aif:`)
  - Экземпляры: `https://aiforenergy.kz/id/` (`id:`)
  - Стандарты: `rdf:`, `rdfs:`, `skos:altLabel`, `prov:wasDerivedFrom`, `xsd:`
- **Именованные графы (Named Graphs, всего 554 249+ триплетов):**
  1. `balkhash-alakol-kz-v1` (~418 855 триплетов) — бассейновый граф объектов и связей;
  2. `hydro-reference` (~108 022 триплета) — гидрологический референс и речная сеть;
  3. `provenance` (~22 597 триплетов) — метаданные источников и артефактов PROV-O;
  4. `semantic` (~5 062 триплета) — онтологические определения и семантические утверждения.
- **Основные классы онтологии:** `CanonicalEntity`, `HydrologicalStation`, `MeteorologicalStation`, `River`, `Lake`, `Reservoir`, `HydropowerPlant`, `WaterBasin`, `Organization`, `CanonicalRelation`, `CanonicalAssertion`, `SourceAsset`, `EvidenceReference`.
- **Белый список предикатов для обхода ИИ-агентом (`traverse_knowledge_graph`):** `flowsInto`, `tributaryOf`, `locatedOn`, `usesReservoir`, `hasObservationSummary`, `monitoredBy`, `partOfBasin`.
- **Пример реального шаблона SPARQL (обход соседей сущности):**
```sparql
PREFIX aif: <https://aiforenergy.kz/ontology/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?pred ?obj ?objLabel WHERE {
  <https://aiforenergy.kz/id/entity/ent_5aeca723ccda530c987931dc336464fd> ?pred ?obj .
  FILTER(?pred IN (aif:locatedOn, aif:usesReservoir, aif:monitoredBy, aif:partOfBasin, aif:flowsInto))
  OPTIONAL { ?obj rdfs:label ?objLabel }
} LIMIT 50
```

---

## 3. Вычислительный движок гидроэнергетического потенциала (T1–T4) и оптимизации

Реализован в `backend/analytics/hydropower_potential.py` и `backend/analytics/hydropower_optimizer.py`.

### 3.1. Четырёхуровневая вложенная модель (T1 → T2 → T3 → T4)

1. **Уровень 1 — Валовой теоретический потенциал ($T_1$):**
   $$P_{\text{gross}} = \rho \cdot g \cdot Q \cdot H_{\text{br}}$$
   где $\rho = 1000\text{ кг/м}^3$, $g = 9{,}80665\text{ м/с}^2$, $Q$ — расход воды ($\text{м}^3/\text{с}$), $H_{\text{br}}$ — брутто-напор (м).
   На бассейновом графе **HydroRIVERS v1.0** (`19 408` речных сегментов `HYRIV_ID → NEXT_DOWN`) выполняется точный алгоритм **Tree-DP** (Weighted Maximum Independent Set за $O(|V|)$), гарантирующий выбор глобально оптимального набора **непересекающихся** виртуальных створов без двойного счёта стока.

2. **Уровень 2 — Технический потенциал ($T_2$):**
   - Гидравлические потери напора в напорном водоводе по уравнению Дарси–Вейсбаха (аппроксимация Суоми–Джайна для коэффициента трения $f$):
     $$H_{\text{net}}(Q) = H_{\text{br}} - f \frac{L}{D} \frac{v^2}{2g} - \sum \xi \frac{v^2}{2g}$$
   - Многоагрегатная кривая КПД турбин Гордона (2001) для типов `Pelton`, `Francis`, `Kaplan` с минимальным техническим расходом $Q_{\min} = \alpha_{\min} Q_d$ и зимним ледово-шуговым коэффициентом готовности.
   - Уравнение водного баланса водохранилища на шаге $t$:
     $$S_{t+1} = S_t + (I_t - Q_{\text{turb}, t} - Q_{\text{spill}, t} - Q_{\text{other}, t})\Delta t - E_{\text{evap}, t} - L_{\text{seep}, t}$$
   - Гарантированная мощность $P_{90}$ рассчитывается по эмпирической кривой обеспеченности Вейбулла:
     $$p_m = \frac{m}{N + 1} \cdot 100\%$$

3. **Уровень 3 — Экономический потенциал ($T_3$):**
   - Коэффициент возврата капитала при ставке дисконтирования $r = 0{,}08$ (WACC) и сроке амортизации $n = 40$ лет:
     $$\text{CRF}(r, n) = \frac{r(1+r)^n}{(1+r)^n - 1}$$
   - Приведённая себестоимость генерации (LCOE) и критерий отбора $\text{LCOE} \le \$0{,}10/\text{кВт}\cdot\text{ч}$ (Gernaat et al., 2017):
     $$\text{LCOE} = \frac{\text{CAPEX} \cdot \text{CRF} + \text{OPEX}_{\text{год}}}{E_{\text{год}}}$$
   - Индикативный тариф РК: `22,5 ₸/кВт·ч` при курсе `485 ₸/USD`.

4. **Уровень 4 — Экологический устойчивый потенциал ($T_4$):**
   - Обязательный экологический пропуск $Q_{\text{env}}$ по методу Теннанта (1976) — по умолчанию `20%` (базовый) или `30%` (строгий), с разделением физики приплотинных (`dam_toe`) и деривационных (`diversion`) створов.
   - Учёт климатических сдвигов CMIP6 (`SSP2-4.5`: $+1{,}5\,^\circ\text{C}, -5\%$ осадков; `SSP5-8.5`: $+3{,}0\,^\circ\text{C}, -15\%$ осадков; `Влажный`: $+1{,}5\,^\circ\text{C}, +10\%$).
   - Избегаемые выбросы CO₂ при углеродоёмкости энергосистемы РК $0{,}65\text{ т CO}_2/\text{МВт}\cdot\text{ч}$:
     $$\text{CO}_{2,\text{avoided}} = \frac{E_{\text{год, МВт}\cdot\text{ч}} \cdot 0{,}65}{1000}\quad [\text{тыс. т/год}]$$

### 3.2. Верификация по 10 ГЭС Или-Балхашского бассейна и 3 рычага оптимизации

Каталог охватывает **9 действующих ГЭС** (`812,69 МВт`: Капшагайская `364,0`, Мойнакская `300,0`, Алматинский каскад `43,7`, Каратальский каскад `35,4`, Коринская `28,5`, Лепсы-2 `16,99`, Верхне-Басканская ГЭС-1 `14,9`, Аксу `5,0`, Верхне-Басканские ГЭС-2+3 `4,2`) и **1 проектную** контррегулирующую Кербулакскую ГЭС (`49,5 МВт`).

Оптимизатор (`backend/analytics/hydropower_optimizer.py`) реализует 3 независимых рычага при жёстком сохранении водного баланса ($S_{13} \ge S_1$, $Q \ge Q_{\text{env}}$):
1. **SLSQP-оптимизация водохранилищ** (Капшагайское и Бестюбинское/Мойнак) по батиметрическим кривым $Z(S), A(S)$ с минимизацией потерь на испарение и удельного расхода воды ($\text{м}^3/\text{кВт}\cdot\text{ч}$).
2. **Оптимальная агрегатная диспетчеризация (BEP)** — перераспределение нагрузки между агрегатами в пик КПД при нулевом дополнительном расходе воды.
3. **Инвестиционный портфель `HiGHS MILP`** (бюджет `$200M`, лимит доп. испарения $\le 20\text{ млн м}^3/\text{год}$), включающий 3 проекта реновации действующих ГЭС (Repowering, `0,0 млн м³` испарения) и **50-летний аудит заиления по кривой Бруна (1953)** (коэффициент задержки наносов $TE$ от $C/I$: Капшагай $TE=95{,}54\%$, Бестюбинское $TE=92{,}85\%$, Кербулак $TE=26{,}84\%$).

---

## 4. Система ML/DL-прогнозирования погоды и рисков (Hybrid Weather Fusion v4.0)

Реализована в `backend/weather/ai_su_ml.py`, `backend/weather/official_reconciler.py`, `scripts/sync_live_weather_kz.py` и `scripts/train_weather_quantile_models.py`.

### 4.1. Постановка задачи и состав ансамбля (76 обученных моделей)

- **Охват:** 139 станций в обучающем корпусе (`1 046 925` суточных строк), **119 активных станций РК** в оперативном инференсе (включая 39 станций Балхаш-Алакольского бассейна).
- **Таргеты (24 параметра):** непрерывные (`tavg_24h`, `tavg_48h`, `tavg_72h`, `tmin_24h`, `tmax_24h`, `wspd_24h`, `pres_24h`, `rhum_24h`, `dwpt_24h`, `prcp_mm_24h`), мультиклассовые (`precip_phase_4class`: Сухо/Дождь/Мокрый снег/Снег; `sky_state_3class`: Ясно/Облачно/Осадки-Туман) и **12 бинарных калиброванных рисков**.

| Семейство моделей | Кол-во файлов | Формат | Назначение |
|---|---|---|---|
| **CatBoost GPU** | `24` | `.cbm` | 5 температурных регрессоров, 4 классификатора базовых явлений, 1 фаза осадков, 14 спектральных моделей (ветер, давление, влажность, точка росы, осадки, небо, 8 экстремальных угроз) |
| **XGBoost** | `24` + `5` MoE | `.json` | 24 общереспубликанские модели + **5 региональных экспертов MoE** (`1_Запад_и_Прикаспий`, `2_Север_и_Центр_Степь`, `3_Восток_и_Алтай`, `4_Юг_и_Пустыни`, `5_Юго-Восток_и_Горы`) |
| **LightGBM** | `10` + `9` CQR | `.txt` | 10 базовых моделей (`tavg 24/48/72h`, `tmin/tmax`, `phase4`, 4 базовых риска) + **9 квантильных моделей CQR** (`q10`, `q50`, `q90` × 24/48/72 ч) |
| **PyTorch Tabular ResNet** | `4` | `.pt` | Нейросеть с residual-блоками и эмбеддингами станций (`352 193` параметра, `resnet_scaler_stats.npz`) для `tavg_24h`, `tavg_48h`, `tmin_24h`, `phase4` |
| **Итого** | **67 базовых + 9 CQR = 76** | `350,8 МБ` | Оптимальные веса `tavg_24h` (SLSQP на `Val_Calib 2024`): **PyTorch ResNet `61,88%`**, **XGBoost `16,79%`**, **LightGBM `16,20%`**, **CatBoost `5,13%`** |

### 4.2. Инженерия признаков (311 признаков, `all_kz_feature_schema.json`)

| Группа признаков | Префиксы в схеме | Кол-во | Физический смысл |
|---|---|---|---|
| Радиальные пространственные соседи | `rad_*` | 90 | Температура, давление и градиенты от ближайших метеостанций в заданных радиусах |
| Наветренная адвекция (Upwind) | `upw_*`, `advect_*` | 84 | Перенос воздушных масс по направлению ветра вверх по потоку |
| Вертикальные градиенты и рельеф | `ev_*`, `elevation`, `latitude`, `longitude`, `in_balkhash_alakol_basin` | 40 | Высотная поясность Тянь-Шаня/Алтая и географическая привязка |
| Лаги и скользящие статистики | `tavg_*`, `tmin_*`, `tmax_*`, `wspd_*`, `pres_*`, `prcp_*`, `snow`, `wdir`, `wpgt` | 48 | Автокорреляция, барические тенденции, инерция фронтов |
| Национальные и макрорегиональные градиенты | `kz_*`, `macro_*`, `radar_*` (NASA POWER NW Урал–Волга) | 32 | Крупномасштабные синоптические волны и северо-западные вторжения |
| Климатология, аномалии и календарь | `clim_*`, `anom_*`, `sin_*`, `cos_*`, `station_code` | 17 | Сезонные нормы, отклонения от климата и циклические гармоники дня года |

### 4.3. Хронологическая валидация (`Test 2025–2026`, 0% утечки) и калибровка

Строгое разбиение по времени: `Train (2015–2022, 887 269 строк)` → `Val_ES (2023, 49 456)` → `Val_Calib (2024, 47 549)` → `Test (2025–2026, 62 651)`.

| Задача | Модель | РК MAE (°C) | РК RMSE (°C) | РК R² (%) | Попадание ±2,5 °C (%) | Прирост к инерции (%) | Бассейн MAE (°C) | Бассейн ±2,5 °C (%) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `tavg_24h` | Persistence (база) | 2,25 | 3,12 | 94,73 | 68,28 | 0,0 | 2,06 | 70,94 |
| `tavg_24h` | **AI-SU Fusion v4.0** | **1,29** | **1,75** | **98,34** | **87,38** | **+42,95** | **1,13** | **90,94** |
| `tavg_48h` | **AI-SU Fusion v4.0** | **2,10** | **2,84** | **95,63** | **69,17** | **+37,70** | **1,76** | **75,66** |
| `tavg_72h` | **AI-SU Fusion v4.0** | **2,73** | **3,64** | **92,87** | **56,82** | **+29,92** | **2,35** | **62,73** |
| `tmin_24h` | **AI-SU Fusion v4.0** | **1,66** | **2,28** | **96,80** | **79,49** | **+38,41** | **1,48** | **82,62** |
| `tmax_24h` | **AI-SU Fusion v4.0** | **1,84** | **2,41** | **97,30** | **73,36** | **+34,59** | **1,83** | **73,57** |

**Квантильная калибровка CQR (P10 / P50 / P90, цель покрытия 80%):** по Балхаш-Алакольскому бассейну на `Test 2025–2026` — CRPS `0,969 / 1,467 / 1,796 °C` (+24/+48/+72 ч), эмпирическое покрытие **`80,3% / 80,5% / 80,2%`**, Spread-Skill Ratio `1,005–1,034`.

**Пороги срабатывания 12 калиброванных рисков (`HAZARD_SPECS` в `backend/weather/ai_su_ml.py`):** заморозки `0,54`, осадки ≥0,1 мм `0,39`, сильные осадки ≥5 мм `0,20`, сильный ветер ≥10 м/с `0,26`, жара ≥30 °C `0,37`, сильная жара ≥35 °C `0,47`, сильный мороз ≤−20 °C `0,46`, экстремальный мороз ≤−25 °C `0,41`, туман `0,30`, гололёд `0,29`, метель `0,17`, штормовой ветер ≥15 м/с `0,20`.

### 4.4. Адаптивная сверка с официальными прогнозами и сопряжение с ГЭС

1. **Официальный парсер и Kalman/MOS-коррекция (`backend/weather/official_reconciler.py`):** загружает официальные суточные прогнозы `ECMWF IFS (50%)`, `NOAA GFS (30%)`, `DWD ICON (20%)` и живые сводки **WMO/ICAO METAR** (15 аэропортов РК). При расхождении уровня ($|\delta| > 1{,}5\,^\circ\text{C}$) или развороте суточного тренда ($|\Delta T_{\text{ML}} - \Delta T_{\text{off}}| > 2{,}0\,^\circ\text{C}$) применяется адаптивное подтягивание $\alpha \in [0;\,0{,}75]$ с учётом согласованности официальных моделей и записью аудита (`official_reconciliation_audit.json`).
2. **Сопряжение с ГЭС:** прогнозы `tavg`, `prcp` и квантили `P10/P50/P90` на +24/+48/+72 ч передаются в модель снеготаяния Хока и турбинные КПД (`hydropower_potential.py`), формируя оперативный прогноз мощности флота ГЭС (`МВт`) и веерный график неопределённости.

---

## 5. Архитектура ИИ-агентов (Decision Agent и Data Digest)

Реализована в `backend/agent_hub/` (`decision_pipeline.py`, `research_agent.py`, `semantic_query_engine.py`, `water_tools.py`, `evidence_contract.py`, `evidence_validator.py`).

### 5.1. Цикл обработки запроса пользователя

```mermaid
sequenceDiagram
    participant U as Пользователь (SPA)
    participant API as FastAPI /api/agent-hub/decision
    participant SQE as Semantic Query Engine / Research Agent
    participant TOOLS as 18 Read-Only Tools (DWH + GraphDB + ML + GIS)
    participant CRAG as CRAG Router & Numeric Firewall
    participant LLM as Claude / AI-SU Local (8010)
    participant DB as App DB (agent_reports)

    U->>API: POST {question, thread_id, model}
    API->>SQE: Разбор интента, сущностей и временного горизонта
    loop До 5 ограниченных раундов
        SQE->>TOOLS: Вызов разрешённых read-only инструментов
        TOOLS-->>SQE: Факты JSON + единицы + источники + GeoJSON
    end
    SQE->>CRAG: Классификация свидетельств (CORRECT / AMBIGUOUS / INCORRECT)
    CRAG->>LLM: Синтез ответа строго из верифицированных фактов
    LLM-->>CRAG: Черновик ответа
    CRAG->>CRAG: audit_numeric_claims (сверка чисел и SI-масштабов)
    CRAG-->>API: Финальный ответ + трассировка + графики + ограничения
    API->>DB: Независимое сохранение отчёта (agent_reports)
    API-->>U: JSON-ответ
```

### 5.2. 18 защищённых read-only инструментов (`backend/agent_hub/water_tools.py`)

- **Гидрология, спутники и баланс:** `get_water_observations`, `trace_water_flow`, `get_water_object_profile`, `analyze_surface_water_area`, `compare_water_evidence`, `get_satellite_products`, `get_basin_coverage`, `get_assessment_evidence`, `get_basin_historical_water`, `get_basin_satellite`, `get_basin_linkage`, `get_basin_population`, `get_water_satellite_pairs`.
- **Погода и ML-форсинг ГЭС:** `get_weather_forecast`, `get_ml_weather_forecast`, `get_ml_hydropower_forecast`.
- **Пространственный отбор и граф знаний:** `spatial_site_query` (возвращает GeoJSON `FeatureCollection` для Chat-to-Map) и `traverse_knowledge_graph` (безопасный обход GraphDB по белому списку предикатов без свободного SPARQL).

### 5.3. Локальный LLM-рантайм и доказательная валидация

- **AI-SU Local (`backend/ai_su_local_api.py`, порт `8010`):** запускается на базе `Qwen3-8B` + LoRA-адаптера `TimurIshmurzinDS/AI-Su-model-8b` (требуется NVIDIA CUDA ≥ 12 ГБ VRAM); при явном выборе `AI-SU Local` облачные LLM никогда не вызываются.
- **Эпистемический контракт и численный фаервол (`evidence_contract.py`, `evidence_validator.py`, `semantic_query_engine.py`):**
  - Внутренние статусы решения: `SATISFIED`, `INSUFFICIENT`, `CONFLICTING`, `NOT_APPLICABLE`.
  - **Многодоменные составные запросы (`semantic_query_engine.py`):** при одновременном обнаружении доменов `FORECAST` и `HYDROPOWER_POTENTIAL` выполняются оба подзапроса в порядке упоминания с рендерингом нумерованных секций (`## 1.`, `## 2.`). Для предотвращения утечки локации из гидроэнергетической части промпта в погодный модуль реализовано выделение погодных клауз (`weather_clause_markers`).
  - **Временной горизонт и словесные даты:** `_parse_target_dates_iso` поддерживает русские/казахские/английские даты и диапазоны, опираясь на текущую дату (`date.today()`) для относительных маркеров (`сегодня`, `завтра`, `послезавтра`), с явным статусом `OUT_OF_HORIZON` при выходе за 7-дневное окно.
  - На 100-вопросном бенчмарке (`scripts/run_agent_gorilla_crag_benchmark.py`): AST Tool-Call Accuracy **`96,0%`**, валидность схем аргументов **`100,0%`**, Deterministic Numeric Hallucination Rate **`0,0%`**, Adversarial Fabricated-Number Detection **`100,0%`**.

---

## 6. Спецификация REST API, безопасность и эксплуатация

### 6.1. Каталог REST API (`139` маршрутов в `backend/`)

| Модуль / префикс | Основные маршруты | Назначение | Доступ / RBAC |
|---|---|---|---|
| **System (`backend/api.py`)** | `GET /api/health`, `/api/ready`, `/api/ready/full`, `/api/data/snapshot`, `/api/data/sources` | Проверки готовности (БД, DWH, миграции, GraphDB, QGIS) и метаданные снимков | Публично (без внутренних секретов) |
| **Auth (`backend/auth/routes.py`)** | `GET /api/auth/config`, `POST /register`, `/login`, `/logout`, `GET /me`, `POST /change-password`, `/forgot-password`, `GET /reset-password/validate`, `POST /reset-password` | Регистрация (первый пользователь = `admin`), JWT-вход, SMTP/локальный сброс пароля | Публично (`/register`, `/login`, `/forgot-password`, `/reset-password`, `/config`), Auth (`/me`, `/change-password`) |
| **Account (`profile/`, `settings/`, `credentials/`, `llm/`)** | `GET/PATCH /api/profile`, `/api/settings`, `GET/POST/PATCH/DELETE /api/credentials*`, `GET/PUT /api/llm/preference`, `GET /api/llm/catalog`, `/api/llm/health` | Профиль, настройки UI, зашифрованные ключи Fernet, выбор LLM | Authenticated (`user` / `admin`, строгая изоляция по `user_id`) |
| **Analytics & Map (`backend/analytics/routes.py`)** | `GET /api/analytics/overview`, `/catalog`, `/relationships`, `/datasets/{dataset}/profile`, `/rows`, `POST /query`, `/explore`, `GET/PUT /dashboard`, `GET /graph*`, `/map/features`, `/map/catalog`, `/map/features/v2`, `/map/hydro-search`, `/map/river-at-point`, `/map/object-relations`, `/hydro/entities/{id}/*` | Каталог DWH, EDA, конструктор графиков, GraphDB-инспектор, национальная карта v2 | Authenticated |
| **Hydropower & Assessment (`backend/analytics/assessment_routes.py`)** | `GET /api/analytics/assessment/hydropower-potential/catalog`, `/basin-summary`, `/plant/{id}`, `POST /calculate`, `GET /optimize/basin`, `/optimize/reservoir/{id}`, `/optimize/portfolio`, `/optimize/robust/{id}`, `/basin-coverage`, `/basin-jrc`, `/basin-population`, `/national-context` | 4-уровневый гидропотенциал Т1–Т4, Tree-DP, оптимизация SLSQP/BEP/HiGHS MILP, калькулятор створа, доказательная база бассейна | Authenticated |
| **Weather & ML (`backend/weather/routes.py`)** | `GET /api/weather/capabilities`, `/tiles/{run}/{var}/{time}/{z}/{x}/{y}.png`, `/vectors/{run}/{var}/{time}`, `/ml/summary`, `/ml/stations`, `/ml/forecast/{id}`, `/ml/station-insight/{id}`, `/ml/point`, `/ml/alerts`, `/ml/reconciliation-status`, `POST /ml/reconcile-official` | COG-тайлы, векторы ветра, ML-прогнозы v4.0 (119 станций), сверка с ECMWF/GFS/ICON и METAR | Authenticated |
| **EO & QGIS (`backend/eo/routes.py`, `backend/gis/routes.py`)** | `GET /api/eo/status`, `/products*`, `/surface-area-analysis*`, `/observations`, `/observations.csv`, `POST /api/eo/imports/upload`, `/discover`, `/jobs`, `/jobs/{id}/retry`; `GET /api/gis/qgis/basins`, `/regions`, `/wms`, `/status` | Спутниковые продукты открытой воды, экспорт CSV, импорт CDSE/GeoTIFF, прокси QGIS WMS | Read: Authenticated; Import/Upload/Jobs: `admin` |
| **Agent Hub & Automation (`backend/agent_hub/routes.py`)** | `GET /api/agent-hub/status`, `GET/POST/PATCH/DELETE /threads*`, `GET/DELETE /reports*`, `POST /decision`, `/digest`, `GET/PATCH /schedule`, `POST /schedule/run-now`, `GET /runs`, `/ingestion-status` | Чаты, Decision Agent, Data Digest, независимые отчёты, расписание и запуски парсера | Authenticated (изоляция по `user_id`; управление расписанием — `admin`) |
| **Ingestion (`backend/ingestion/routes.py`)** | `GET /api/ingestion/health`, `POST /upload`, `/events`, `GET /jobs`, `/jobs/{id}`, `POST /jobs/{id}/process` | Загрузка и обработка пользовательских файлов и событий | `admin` / Authenticated |

### 6.2. Модель безопасности

- **Пароли и токены:** хэширование `Argon2`, подпись JWT (`JWT_SECRET_KEY`, `JWT_ALGORITHM=HS256`), `HttpOnly` + `SameSite=Lax` cookie (`SESSION_COOKIE_SECURE=true` под HTTPS / Cloudflare Tunnel).
- **Секреты пользователей:** шифрование API-ключей симметричным ключом `CREDENTIAL_ENCRYPTION_KEY` (Fernet); ключи маскируются в ответах API.
- **Защита данных и запросов:** параметризованные SQL-запросы SQLAlchemy, белый список таблиц/витрин в EDA и инструментах агента, строгий белый список предикатов в `traverse_knowledge_graph`, HTTP security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `COOP`, `Permissions-Policy`), настраиваемые `CORS_ORIGINS` и `ALLOWED_HOSTS`.

### 6.3. Аппаратные требования, переменные окружения и эксплуатация

- **Минимальные требования (`core` — App + App DB + DWH + Weather ML + Hydropower):** 4 vCPU, 8 ГБ RAM (рекомендуется 16 ГБ RAM), 20 ГБ SSD.
- **Профиль `full` (+ Ontotext GraphDB + QGIS Server):** 8 vCPU, 16–32 ГБ RAM, 30 ГБ SSD, лицензия `graphdb.license`.
- **Опциональный `local-ai` (`AI-Su-model-8b`):** NVIDIA GPU ≥ 12 ГБ VRAM (CUDA).

**Ключевые группы переменных окружения (полный шаблон в `.env.container.example` и `.env.example`, 72 переменные):**
- **Сеть и приложение:** `APP_ENV`, `AI_SU_IMAGE`, `AI_SU_BIND_ADDRESS`, `AI_SU_PORT`, `AI_SU_PUBLIC_DOMAIN`, `ALLOWED_HOSTS`, `CORS_ORIGINS`, `FRONTEND_URL`, `CLOUDFLARE_TUNNEL_TOKEN`.
- **Базы данных и хранилища:** `DATABASE_URL`, `APP_DB_PASSWORD`, `APP_DB_PORT`, `DWH_DATABASE_URL`, `DWH_DB_PASSWORD`, `DWH_DB_PORT`, `AI_SU_DATASET_ROOT`, `SNAPSHOT_ROOT`, `QGIS_DATA_ROOT`, `FORECAST_STORE_ROOT`, `FORECAST_STORAGE_QUOTA_BYTES`.
- **Граф знаний и ГИС:** `GRAPHDB_URL`, `GRAPHDB_PORT`, `GRAPHDB_REPOSITORY`, `GRAPHDB_LICENSE_PATH`, `GRAPHDB_SEMANTIC_GRAPH`, `GRAPHDB_PROVENANCE_GRAPH`, `QGIS_WMS_INTERNAL_URL`, `QGIS_PORT`.
- **Аутентификация, безопасность и SMTP:** `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `CREDENTIAL_ENCRYPTION_KEY`, `REGISTRATION_ENABLED`, `SESSION_COOKIE_SECURE`, `PLATFORM_ADMIN_EMAILS`, `PASSWORD_RESET_DEV_MODE`, `PASSWORD_RESET_EXPIRE_MINUTES`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_USE_SSL`, `SMTP_STARTTLS`.
- **LLM и автоматизация:** `ANTHROPIC_API_KEY`, `CLAUDE_MODEL`, `DECISION_AGENT_MODE`, `AI_SU_LOCAL_ENABLED`, `AI_SU_LOCAL_URL`, `AI_SU_LOCAL_MODEL`, `AI_SU_LOCAL_API_KEY`, `HF_DATASET_REPO`, `HF_MODEL_REPO`, `HF_TOKEN`, `FORECAST_SYNC_ENABLED`, `FORECAST_SYNC_PROFILE`, `FORECAST_SYNC_INTERVAL_SECONDS`, `CDSE_STAC_URL`, `CDSE_S3_ENDPOINT`, `CDSE_S3_ACCESS_KEY`, `CDSE_S3_SECRET_KEY`.

**Развёртывание одной командой (production Docker):**
```bash
# Linux / macOS
curl -fsSL https://raw.githubusercontent.com/TimurIshmurzinDS/AI-SU/main/scripts/quick_deploy.sh | bash
```
```powershell
# Windows PowerShell
irm https://raw.githubusercontent.com/TimurIshmurzinDS/AI-SU/main/scripts/quick_deploy.ps1 | iex
```

**Локальный перезапуск в среде разработки (Windows PowerShell):**
```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start_platform_windows.ps1 -IncludeQgis
```
Скрипт автоматически сбрасывает системные прокси-переменные для `127.0.0.1`, освобождает порт `8000` (включая осиротевшие дочерние воркеры `uvicorn multiprocessing.spawn`), запускает контейнеры инфраструктуры (`Postgres`, `DWH`, `GraphDB`, `QGIS`, `aisu-local-runtime`), выполняет миграции `backend.database.migrate`, записывает `.runtime/data/deployment-state.json` (для прохождения `/api/ready`), публикует снимок приложения и проверяет готовность через `curl.exe --noproxy "*"`.

**Известные технические ограничения:**
1. Горизонт оперативного прогноза погоды и погодного форсинга ГЭС ограничен скользящим 7-дневным окном (`sync_live_weather_kz.py` + `reconcile_weather_with_official.py`); в локальном dev-режиме без профиля `live-data` обновление запускается вручную или системным планировщиком.
2. Профиль `full` (GraphDB) требует валидную лицензию Ontotext (`GRAPHDB_LICENSE_PATH`), которая не включается в публичные репозитории.
3. Полный сырой архив спутниковых исходников (> 60 ГБ) не входит в базовый пакет развёртывания `AI-Su-dataset` (4,86 ГБ) и используется только при пересборке ДЗЗ-продуктов с нуля.
