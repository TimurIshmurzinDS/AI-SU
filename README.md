# AI-SU (AI-For-Energy)

AI-SU is an evidence-aware operational platform for hydrology, water resources, hydropower optimization, and ML/DL weather forecasting across Kazakhstan and the transboundary Ili-Balkhash (Balkhash-Alakol) basin.

The project is split cleanly into two repositories:

- **Code (GitHub)**: [TimurIshmurzinDS/AI-SU](https://github.com/TimurIshmurzinDS/AI-SU) — Backend (FastAPI), Frontend (React 19 + TypeScript + Vite), ETL Parser (`AI-For-Energy-parser`), Dockerfiles, Compose stack, tests, and current documentation.
- **Data, ML Models, Snapshots & Containers (Hugging Face)**: [TimurIshmurzinDS/AI-Su-dataset](https://huggingface.co/datasets/TimurIshmurzinDS/AI-Su-dataset) — PostgreSQL DWH dump (`hydro_dwh`, 84 tables / 46 views), Ontotext GraphDB N-Quads (`hydro-kg`, 554,249 triples), AI-SU Hybrid Weather Fusion v4.0 models (67 models + CQR quantiles), live 7-day COG forecast store, Gold Parquet DWH marts, GeoJSON basin/hydrography layers, QGIS project, and prebuilt Docker container image archive (`containers/ai-su-app-latest.tar.gz`).
- **Optional local LLM adapter (Hugging Face)**: [TimurIshmurzinDS/AI-Su-model-8b](https://huggingface.co/TimurIshmurzinDS/AI-Su-model-8b)

For a complete technical and scientific overview of the platform, see [description.md](description.md) and [docs/HYDROPOWER_POTENTIAL_CALCULATION_GUIDE.md](docs/HYDROPOWER_POTENTIAL_CALCULATION_GUIDE.md).

---

## Core Capabilities

1. **Auditable Data Warehouse & Knowledge Graph**
   - PostgreSQL + PostGIS DWH (`84` tables, `46` analytical views) + 9 canonical Gold Parquet marts with automated DQ audit.
   - Ontotext GraphDB semantic knowledge graph (`554,591` triples, `465` entities, `820` relations, `27` ontology classes).
2. **4-Tier Hydropower Potential & Water-Saving Optimization**
   - Nested Tier 1–4 physical/economic/ecological hydropower assessment + exact `Tree-DP` over `19,408` HydroRIVERS reaches.
   - Reservoir optimization (`SLSQP`), turbine efficiency (`BEP`), Brune sedimentation audit, repowering & expansion portfolio (`HiGHS MILP`), and 25-year robust analysis (`P10 / P50 / P90`).
3. **AI-SU Hybrid Weather Fusion v4.0 ULTIMATE**
   - 67 trained models (`PyTorch Tabular ResNet` + `XGBoost` + `LightGBM` + `CatBoost`) + 9 CQR quantile models across 119 active Kazakhstan stations.
   - Live 7-day 6-hour COG raster & wind-vector tile server (`ECMWF IFS`, `NOAA GFS`, `DWD ICON`, `AI-SU v4.0`), adaptive Official NWP/METAR reconciler (`POST /api/weather/ml/reconcile-official`), and direct hydropower forcing.
4. **AI Decision Agent with Epistemic Contract & Numeric Firewall**
   - 18 read-only DWH/GraphDB/GIS/EO/Weather tools, including Chat-to-Map (`spatial_site_query`) and whitelisted GraphDB traversal (`traverse_knowledge_graph`).
   - Compound multi-domain query execution (e.g. weather + hydropower in one prompt with weather-clause location scoping), Russian/Kazakh/English verbal date & out-of-horizon detection, deterministic numeric firewall (`audit_numeric_claims`), and 3-way CRAG routing (`CORRECT` / `AMBIGUOUS` / `INCORRECT`).
5. **Multilingual Frontend SPA (`RU / KK / EN`)**
   - Fluid 12-column full-width Dashboard (5 KPIs, HydroRIVERS T1–T4 cascade chart, 72h forecast strip, 6 weather alerts, 8 KZ basins, recent reports & quick-ask bar), Interactive Map (Leaflet + QGIS WMS + COG weather layers + Chat-to-Map), Hydropower & Weather ML Analytics, Data Lake & Graph Explorer, AI Agent Workspace, Reports, and Automation.

---

## One-Command Deployment (Docker)

### Prerequisites
- Docker Desktop (Windows 10/11) or Docker Engine + Compose v2 (Ubuntu 22.04/24.04 / macOS)
- Git and Python 3.11+

### Linux / macOS (single command)
```bash
curl -fsSL https://raw.githubusercontent.com/TimurIshmurzinDS/AI-SU/main/scripts/quick_deploy.sh | bash
```

### Windows PowerShell (single command)
```powershell
irm https://raw.githubusercontent.com/TimurIshmurzinDS/AI-SU/main/scripts/quick_deploy.ps1 | iex
```

What this single command does automatically:
1. Clones `https://github.com/TimurIshmurzinDS/AI-SU.git`
2. Downloads all data, DWH/GraphDB snapshots, 67 Weather ML v4.0 models, forecast COG rasters, and loads the prebuilt `ai-su-app:latest` container image from Hugging Face (`TimurIshmurzinDS/AI-Su-dataset`)
3. Generates `.env` with cryptographically random secrets (`APP_DB_PASSWORD`, `DWH_DB_PASSWORD`, `JWT_SECRET_KEY`, `CREDENTIAL_ENCRYPTION_KEY`)
4. Restores the full PostgreSQL DWH (`84` tables, `46` views, `20.2M` rows), runs app migrations, and waits for `http://127.0.0.1:8000/api/ready`

Open **`http://127.0.0.1:8000/register`** — the very first registered user automatically becomes `admin`. For real SMTP password-reset emails, set `SMTP_HOST`, `SMTP_FROM`, `SMTP_USERNAME`, and `SMTP_PASSWORD` in `.env` (on `localhost`, password recovery works immediately via in-browser reset link).

### Step-by-step / Custom Profiles
```bash
git clone https://github.com/TimurIshmurzinDS/AI-SU.git
cd AI-SU
pip install huggingface_hub
python scripts/download_hf_dataset.py --dest ./dataset --load-containers
cp .env.container.example .env
# Edit .env, then run:
./scripts/up.sh --profile core --no-build      # Core (App + DWH + Weather ML + Hydropower)
./scripts/up.sh --profile full --no-build      # Full (+ GraphDB + QGIS Server)
```

For detailed deployment, Cloudflare Tunnel publishing, and upgrade/recovery procedures, see:
- [docs/container_deployment.md](docs/container_deployment.md)
- [docs/container_upgrade_and_recovery.md](docs/container_upgrade_and_recovery.md)

---

## Local Development

```powershell
# Recommended one-command local restart on Windows (starts/verifies Docker DBs, GraphDB, QGIS,
# runs migrations, writes .runtime/data/deployment-state.json, frees port 8000, starts backend & Vite):
powershell -ExecutionPolicy Bypass -File .\scripts\start_platform_windows.ps1 -IncludeQgis

# Or manual setup:
python -m venv .venv
.\.venv\Scripts\pip install --index-url https://download.pytorch.org/whl/cpu torch
.\.venv\Scripts\pip install -r requirements-all.txt

# Backend API (port 8000)
.\.venv\Scripts\python.exe -m uvicorn backend.api:app --host 127.0.0.1 --port 8000

# Frontend SPA (port 5173)
cd frontend && npm ci && npm run dev -- --host 127.0.0.1 --port 5173
```

---

## Verification & Testing

```powershell
# Backend unit & integration tests
.\.venv\Scripts\python.exe -m pytest backend/analytics backend/agent_hub backend/weather backend/auth backend/gis -q

# Frontend tests & production build
cd frontend
npm run test:map
npm run test:weather
npm run build
```

---

## Documentation Index

- [docs/AI-SU_USER_GUIDE.md](docs/AI-SU_USER_GUIDE.md) — Comprehensive User Guide & UI Reference (RU) ([PDF](frontend/public/documents/ai-su-user-guide.pdf))
- [docs/AI-SU_TECHNICAL_SPECIFICATION.md](docs/AI-SU_TECHNICAL_SPECIFICATION.md) — Engineering Technical Specification: Architecture, DWH/KG Schemas, Hydropower & Weather ML Models, API (RU) ([PDF](frontend/public/documents/ai-su-specification.pdf))
- [description.md](description.md) — Platform overview & summary (RU)
- [docs/HYDROPOWER_POTENTIAL_CALCULATION_GUIDE.md](docs/HYDROPOWER_POTENTIAL_CALCULATION_GUIDE.md) — Mathematical & engineering guide for 4-tier hydropower potential
- [docs/AI_SU_IMPROVEMENT_RESEARCH.md](docs/AI_SU_IMPROVEMENT_RESEARCH.md) — Technical roadmap & research notes
- [docs/container_deployment.md](docs/container_deployment.md) — Docker deployment & Cloudflare Tunnel guide
- [docs/container_upgrade_and_recovery.md](docs/container_upgrade_and_recovery.md) — Upgrade, backup, and snapshot recovery
- [docs/data-storage.md](docs/data-storage.md) — Data & artifact storage separation policy
- [docs/earth_observation_qgis.md](docs/earth_observation_qgis.md) — Satellite EO & QGIS Server integration
- [docs/forecast_sources.md](docs/forecast_sources.md) — NWP & ML weather forecast sources & official reconciler
- [docs/PROJECT_LAYOUT.md](docs/PROJECT_LAYOUT.md) — Repository layout
- [docs/paper/](docs/paper/) — IEEE scientific paper draft & figures
