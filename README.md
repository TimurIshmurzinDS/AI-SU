# AI-SU (AI-For-Energy)

AI-SU is an evidence-aware operational platform for hydrology, water resources, hydropower optimization, and ML/DL weather forecasting across Kazakhstan and the transboundary Ili-Balkhash (Balkhash-Alakol) basin.

The project is split cleanly into two repositories:

- **Code (GitHub)**: [TimurIshmurzinDS/AI-For-Energy](https://github.com/TimurIshmurzinDS/AI-For-Energy) — Backend (FastAPI), Frontend (React 19 + TypeScript + Vite), ETL Parser (`AI-For-Energy-parser`), Dockerfiles, Compose stack, tests, and current documentation.
- **Data, ML Models, Snapshots & Containers (Hugging Face, private)**: [TimurIshmurzinDS/AI-Su-dataset](https://huggingface.co/datasets/TimurIshmurzinDS/AI-Su-dataset) — PostgreSQL DWH dump (`hydro_dwh`, 84 tables / 46 views), Ontotext GraphDB N-Quads (`hydro-kg`, 554,591 triples), AI-SU Hybrid Weather Fusion v4.0 models (67 models + CQR quantiles), live 7-day COG forecast store, Gold Parquet DWH marts, GeoJSON basin/hydrography layers, QGIS project, and prebuilt Docker container image archive (`containers/ai-su-app-latest.tar.gz`).
- **Optional local LLM adapter (Hugging Face, private)**: [TimurIshmurzinDS/AI-Su-model-8b](https://huggingface.co/TimurIshmurzinDS/AI-Su-model-8b)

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
   - Live 7-day 6-hour COG raster & wind-vector tile server (`ECMWF IFS`, `NOAA GFS`, `DWD ICON`, `AI-SU v4.0`) + direct hydropower forcing.
4. **AI Decision Agent with Epistemic Contract & Numeric Firewall**
   - 18 read-only DWH/GraphDB/GIS/EO/Weather tools, including Chat-to-Map (`spatial_site_query`) and whitelisted GraphDB traversal (`traverse_knowledge_graph`).
   - Deterministic numeric firewall (`audit_numeric_claims`) and 3-way CRAG routing (`CORRECT` / `AMBIGUOUS` / `INCORRECT`).
5. **Multilingual Frontend SPA (`RU / KK / EN`)**
   - Dashboard, Interactive Map (Leaflet + QGIS WMS + COG weather layers + Chat-to-Map), Hydropower & Weather ML Analytics, Data Lake & Graph Explorer, AI Agent Workspace, Reports, and Automation.

---

## Quick Deployment (Docker Compose)

### Prerequisites
- Docker Desktop (Windows 10/11) or Docker Engine + Compose v2 (Ubuntu 22.04/24.04)
- Git and Python 3.11+ (with `huggingface_hub` for downloading the private dataset)
- Read access token (`HF_TOKEN`) for `TimurIshmurzinDS/AI-Su-dataset`

### 1. Clone the code repository
```bash
git clone https://github.com/TimurIshmurzinDS/AI-For-Energy.git
cd AI-For-Energy
```

### 2. Download data, snapshots & prebuilt container from Hugging Face
```bash
pip install huggingface_hub
HF_TOKEN=<your_hf_token> python scripts/download_hf_dataset.py --dest ./dataset --load-containers
```
*(Omit `--load-containers` if you prefer to build the `ai-su-app` image locally from source.)*

### 3. Configure environment
Copy `.env.container.example` to `.env` and replace all `CHANGE_ME` values (database passwords, JWT secret, Fernet encryption key, and optional `ANTHROPIC_API_KEY`):
```bash
cp .env.container.example .env
```

### 4. Start the platform
- **Core stack** (App + App DB + DWH + Weather ML + Hydropower + Frontend):
  - Windows PowerShell: `.\scripts\up.ps1 -Profile core -NoBuild` *(remove `-NoBuild` to build locally)*
  - Linux / macOS: `./scripts/up.sh --profile core --no-build`
- **Full stack** (adds Ontotext GraphDB + QGIS Server; requires `GRAPHDB_LICENSE_PATH`):
  - Windows PowerShell: `.\scripts\up.ps1 -Profile full -NoBuild`
  - Linux / macOS: `./scripts/up.sh --profile full --no-build`

Wait for readiness at `http://127.0.0.1:8000/api/ready` and open `http://127.0.0.1:8000`.

For detailed deployment, Cloudflare Tunnel publishing, and upgrade/recovery procedures, see:
- [docs/container_deployment.md](docs/container_deployment.md)
- [docs/container_upgrade_and_recovery.md](docs/container_upgrade_and_recovery.md)

---

## Local Development

```powershell
# Python environment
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

- [description.md](description.md) — Complete platform specification (RU)
- [docs/HYDROPOWER_POTENTIAL_CALCULATION_GUIDE.md](docs/HYDROPOWER_POTENTIAL_CALCULATION_GUIDE.md) — Mathematical & engineering guide for 4-tier hydropower potential
- [docs/AI_SU_IMPROVEMENT_RESEARCH.md](docs/AI_SU_IMPROVEMENT_RESEARCH.md) — Technical roadmap & research notes
- [docs/container_deployment.md](docs/container_deployment.md) — Docker deployment & Cloudflare Tunnel guide
- [docs/container_upgrade_and_recovery.md](docs/container_upgrade_and_recovery.md) — Upgrade, backup, and snapshot recovery
- [docs/data-storage.md](docs/data-storage.md) — Data & artifact storage separation policy
- [docs/earth_observation_qgis.md](docs/earth_observation_qgis.md) — Satellite EO & QGIS Server integration
- [docs/forecast_sources.md](docs/forecast_sources.md) — NWP & ML weather forecast sources
- [docs/PROJECT_LAYOUT.md](docs/PROJECT_LAYOUT.md) — Repository layout
- [docs/paper/](docs/paper/) — IEEE scientific paper draft & figures
