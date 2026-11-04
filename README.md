# AI-SU

AI-SU is an evidence-aware operational platform for hydrology, water resources, and hydropower analysis across Kazakhstan and all eight water-management basins. It combines a national map, PostgreSQL data warehouse, semantic knowledge graph, source-backed river topology, forecast-model catalogue, Earth-observation workflows, and a bounded AI analyst.

The language model is not an authoritative data source. Facts, identifiers, calculations, geometry, citations, and provenance come from read-only platform tools and deterministic layers. Claude can plan up to five bounded retrieval rounds across the approved DWH/KG catalogue; tool validation and provenance remain backend-enforced.

- Project: [github.com/TimurIshmurzinDS/AI-For-Energy](https://github.com/TimurIshmurzinDS/AI-For-Energy)
- Optional local model: [AI-Su-model-8b](https://huggingface.co/TimurIshmurzinDS/AI-Su-model-8b) — private v0.3.0 release, exposed as `aisu-local`
- Dataset and deployment snapshot: [AI-Su-dataset](https://huggingface.co/datasets/TimurIshmurzinDS/AI-Su-dataset) — private release

## Container quick start

Supported hosts are Windows 10/11 with Docker Desktop and Ubuntu 22.04/24.04 with Docker Engine plus Compose v2. Copy `.env.container.example` to the ignored `.env`, replace every `CHANGE_ME` value, then run one command:

```powershell
.\scripts\up.ps1 -Profile core
```

```bash
./scripts/up.sh --profile core
```

Use `full` to add GraphDB and QGIS; it requires an authorized GraphDB licence. The wrappers validate configuration and ports before mutation, build the application image, initialize or safely restore the stores, and wait for `http://127.0.0.1:8000/api/ready`. See [container deployment](docs/container_deployment.md) and [upgrade/recovery](docs/container_upgrade_and_recovery.md). Legacy host-level installers remain available for development and specialized GPU setups.

`core` and `full` start entirely from the packaged image and snapshot. Forecast data already present in the snapshot stays available offline. To refresh official GFS and ECMWF AIFS products on a connected host, add `-LiveData` on Windows or `--live-data` on Ubuntu; the scheduler applies model-specific horizons and storage quotas:

```powershell
.\scripts\up.ps1 -Profile core -LiveData
```

```bash
./scripts/up.sh --profile core --live-data
```

On Linux, publish the same container stack at `https://aisu.space` through an outbound-only Cloudflare Tunnel after placing its remotely managed tunnel token in the private `.env`:

```bash
./scripts/up.sh --profile core --cloudflare
```

In Cloudflare, route the public hostname `aisu.space` to the internal service `http://app:8000`. The application and database ports remain bound to loopback; see [container deployment](docs/container_deployment.md#publish-aisuspace-through-cloudflare-tunnel).

## Overview

The platform supports:

- source acquisition, immutable raw assets, checksums, and record-level provenance;
- canonical identity resolution for stations, rivers, lakes, reservoirs, hydropower plants, organizations, and regions;
- numerical and temporal analysis in PostgreSQL DWH;
- topology and source-backed semantic relations in GraphDB;
- physical geometry, representative points, EO analysis zones, and QGIS publication;
- Sentinel-2 catalogue and bounded NDWI workflows where suitable imagery is available;
- an evidence pipeline with Claude by default and an optional AI-Su Local evidence synthesizer;
- dashboards, a Data Lake catalogue, a knowledge-graph viewer, an application map, analytics, and automation controls.

The application scope is Kazakhstan-first and basin-aware. Global records may be retained as context or reference data, but they do not enter the application layer unless their country/basin membership or entity link is supported by evidence.

## Architecture

```mermaid
flowchart TD
    S[Registered data sources] --> P[Parser: Raw/Bronze, extraction, validation]
    P --> C[Canonical identity and scope resolution]
    C --> D[(PostgreSQL DWH)]
    C --> K[(GraphDB knowledge graph)]
    C --> G[(Spatial registry / QGIS)]
    C --> O[Earth observation catalogue and derived evidence]
    D --> T[Safe read-only semantic tools]
    K --> T
    G --> T
    O --> T
    T --> A[Claude bounded plan / observe loop]
    T --> L[Optional AI-Su Local deterministic route]
    A --> V[Evidence trace and claim validation]
    L --> V
    V --> U[FastAPI + React application]
```

The backend owns tool safety, dataset allowlists, read-only execution, canonical identity, numerical/statistical calculations, provenance and tenant boundaries. Claude chooses among the registered tools and can request follow-up retrieval, but cannot execute arbitrary mutations or access datasets outside the basin-facing allowlist. `DECISION_AGENT_MODE=legacy_pipeline` is an explicit rollback mode; `research_tool_loop` is the production default.

## Evidence pipeline

The Decision Agent performs:

1. interpret and decompose the complete user question;
2. inspect the approved data catalogue when the schema is unknown;
3. call safe DWH/KG/platform tools and observe their results;
4. perform up to five bounded follow-up retrieval rounds;
5. synthesize every requested part from the returned facts;
6. attach a machine-readable tool/evidence trace and user-facing technical details;
7. apply deterministic safety, scope and provenance controls.

The internal semantic decisions are `SATISFIED`, `INSUFFICIENT`, `CONFLICTING`, and `NOT_APPLICABLE`. The application maps them to user-facing answer, partial/insufficient, conflict, or abstention behavior. Generic numerical rows do not satisfy a causal or impact requirement unless the required analytical basis is present.

## Data layers

| Layer | Responsibility |
|---|---|
| PostgreSQL DWH | Canonical dimensions, observations, time series, deterministic aggregates, and analytical views |
| Knowledge Graph | Ontology, canonical entities, source-backed relations, hydrological topology, and PROV-O links |
| Spatial Registry | Versioned source-backed points, lines, polygons, geometry roles, and validation status |
| Earth Observation | Scene metadata, bounded analysis zones, spectral inputs, and explicitly derived products |
| Provenance | Source registry, immutable assets, checksums, locators, processing lineage, and evidence links |

Current counts are intentionally not copied into this README. Use the current immutable snapshot manifest and the application Data Lake catalogue rather than stale documentation values.

### Satellite import

Data Lake now accepts local GeoTIFF/COG, explicitly mapped Sentinel-2 JP2 sets, STAC Item JSON, and selected Copernicus Data Space Sentinel-2 L2A scenes. Both inputs use the same persistent ingestion jobs and normalized scene/assets/run/observation model. The bounded `ndwi-b03-b08-v3` profile publishes five provenance-backed water metrics to `vw_eo_water_observations`, with CSV export, EDA deep-linking, and a linked GeoJSON/GeoTIFF map artifact. Upload, discovery, execution, and retry are admin-only; catalogue and published observation reads follow the existing authenticated access model.

Required metadata, radiometry rules, limits, API routes, metric denominators, and reproducible tests are documented in [docs/earth_observation_qgis.md](docs/earth_observation_qgis.md). Local import needs no external API. Copernicus catalogue discovery is public, while reading CDSE S3 band assets requires server-side credentials configured only in the ignored `.env` or a secret store.

## Hydrology and hydropower capabilities

The current data model and analytical routes cover hydrological stations, discharge, water level, water-level change, critical levels, inflow and release when source-backed, rivers, lakes, reservoirs, HPP capacity and generation, HPP–station topology, water-quality summaries, spatial relations, and bounded EO products.

Important constraints:

- missing data is not zero;
- statistical association is not causality;
- a representative point is not physical river or waterbody geometry;
- surface area is not storage volume without a source-backed area–volume relationship;
- gauge discharge is not turbine discharge;
- a complete water balance requires precipitation, evaporation, withdrawals, storage change, and other relevant components, which are not universally available;
- EO-derived area is a derived observation and is not a source assertion or independently validated volume estimate.

## LLM provider

Claude remains the default production model and the Data Digest provider. For Decision Agent it operates a bounded five-round research loop over backend-owned read-only tools; factual output is followed by technical evidence details. Decision Agent can optionally use the independently evaluated AI-Su v0.3.0 adapter without any Anthropic call. An explicit `AI-Su Local` request never falls back to an external LLM: local failures produce a deterministic backend-safe response and diagnostic metadata. The base installer does not download or load local model weights; pass `-IncludeLocalModel` on Windows or `--include-local-model` on Ubuntu to install and start the CUDA service explicitly.

## Installation

### Prerequisites

- Python 3.11 or 3.12;
- Node.js compatible with `frontend/package.json`;
- Docker Desktop on Windows or Docker Engine with Compose v2 on Ubuntu;
- GraphDB licensing supplied locally when required by the selected image;
- PowerShell 5.1 or newer on Windows, or Ubuntu 22.04/24.04 with `sudo` access.

No GPU, Ollama, local model weights, CUDA, PyTorch, Transformers or PEFT installation is required for the default Claude deployment. The optional AI-Su deployment requires an NVIDIA CUDA GPU; a 12 GB VRAM host is the currently verified minimum configuration for the quantized 8B runtime.

The automated installers are intended for a local or loopback-bound demo host. They do not make the deployment internet-safe and they never invent a GraphDB licence or an Anthropic key.

### From a private GitHub clone: download everything and deploy

The release data is downloaded from the private Hugging Face dataset repository. The approved bundle includes the DWH/KG snapshots, GIS/QGIS files, OCR language data and the authorized GraphDB licence. With the local-model flag, the installer also downloads the pinned AI-Su adapter and Qwen base into the ignored model cache and verifies a real CUDA inference before reporting success. Git authenticates through the configured Git credential manager; the bootstrap asks for a Hugging Face read token if `HF_TOKEN` is not already set. Neither token is written to the repository.

On a GPU demo/server host, append `-IncludeLocalModel` (Windows) or `--include-local-model` (Ubuntu) to the commands below. The flag verifies `nvidia-smi`, installs the isolated `.venv-qlora`, enables `AI_SU_LOCAL_ENABLED=true`, starts the pinned AI-Su revision on port 8010 and waits for its health endpoint. The first inference may download/load the pinned Qwen base and private adapter, so `HF_TOKEN` must have read access to both repositories.

Windows PowerShell (after installing Git, Python 3.12, Node.js LTS and Docker Desktop):

```powershell
$ErrorActionPreference='Stop'; git clone https://github.com/TimurIshmurzinDS/AI-For-Energy.git; if ($LASTEXITCODE -ne 0) { throw 'git clone failed' }; Set-Location AI-For-Energy; powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\bootstrap_windows.ps1 -IncludeQgis -IncludeLocalModel -Production -PromptEnvironment
```

Ubuntu 22.04/24.04 (the command installs the small bootstrap prerequisites, clones the private repository, downloads the private HF bundle and starts installation):

```bash
sudo apt-get update && sudo apt-get install -y git python3 python3-venv && git clone https://github.com/TimurIshmurzinDS/AI-For-Energy.git && cd AI-For-Energy && chmod +x scripts/*.sh && ./scripts/bootstrap_ubuntu.sh --include-qgis --include-local-model --production --prompt-env
```

When `--prompt-env`/`-PromptEnvironment` is shown, paste the full private `.env`, then enter `__AI_ENERGY_ENV_END__` on its own line. At minimum, the deployment owner must supply a valid `ANTHROPIC_API_KEY`; public-domain deployment additionally requires production host, CORS, registration and reverse-proxy/TLS settings described under Security.

### One-command Windows installation from a release bundle

Put these files in one directory:

- `AI-For-Energy-source.zip` (required);
- `AI-For-Energy-docker-core-images.zip` (optional, useful offline);
- `AI-For-Energy-docker-qgis-image.zip` (optional, only with QGIS);
- the extracted private `AI-Su-dataset` hand-off or its ZIP (required for the current DWH/KG state);
- the authorized `graphdb.license` (already present in the approved private hand-off, or supply it separately when using another bundle);
- a private `.env` (optional; use it only when you already configured `ANTHROPIC_API_KEY`).

Open PowerShell in that directory and run one command:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; Expand-Archive -LiteralPath '.\AI-For-Energy-source.zip' -DestinationPath '.\installed' -Force; & '.\installed\AI-For-Energy\scripts\install_windows.ps1' -BundleDirectory (Get-Location) -IncludeQgis -IncludeLocalModel -Production -PromptEnvironment"
```

With `-PromptEnvironment`, paste the complete private `.env` text and finish with a line containing only `__AI_ENERGY_ENV_END__`. The text is written only to the ignored local `.env`; it is not passed as a command-line argument and is not committed. Alternatively, omit `-PromptEnvironment` and put a private `.env` beside the ZIP files, or pass `-EnvironmentFile C:\secure\AI-For-Energy.env`. If none is supplied, the installer creates `.env` from the public template. If QGIS is not needed, remove `-IncludeQgis`. The installer:

1. checks Docker Desktop, Python 3.12, Node.js and Compose;
2. loads optional offline Docker image bundles;
3. creates `.env` without overwriting an existing one and generates missing local application secrets;
4. installs the unified Python environment and frontend packages;
5. creates Docker volume/network resources and starts PostgreSQL, DWH and available optional services;
6. detects the deployment snapshot, verifies checksums, restores 404,501 DWH table rows and 22,767 GraphDB triples, and verifies the restored counts;
7. restores the packaged QGIS/EO-derived layers, basin shapefile and OCR language data;
8. starts AI-Su Local when requested, loads the pinned model on CUDA and requires a successful bounded inference;
9. starts FastAPI and Vite in hidden processes;
10. waits for strict readiness endpoints, creates/resets a random initial administrator and writes its credentials plus process logs to ignored `.runtime/`.

The final URLs are `http://127.0.0.1:5173` and `http://127.0.0.1:8000/docs`. If GraphDB has no authorized licence, installation continues in degraded mode and prints an explicit warning.

### One command from an already extracted repository

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install_windows.ps1 -BundleDirectory .. -IncludeQgis -IncludeLocalModel -Production -PromptEnvironment
```

Run `Get-Help .\scripts\install_windows.ps1 -Detailed` or inspect the declared parameters for offline bundles, an explicit GraphDB licence path, install-only mode and dependency/image skips.

### One-command Ubuntu installation

Supported hosts are Ubuntu 22.04 and 24.04. Put the extracted private HF dataset and the source ZIP in one directory. The approved private hand-off already contains the authorized GraphDB licence; for a different hand-off, place `graphdb.license` beside the bundle. Then run:

```bash
sudo apt-get update && sudo apt-get install -y unzip && unzip -o AI-For-Energy-source.zip -d installed && chmod +x installed/AI-For-Energy/scripts/*.sh && installed/AI-For-Energy/scripts/install_ubuntu.sh --bundle-dir "$PWD" --include-qgis --include-local-model --production --prompt-env
```

From an existing private clone:

```bash
chmod +x scripts/*.sh
./scripts/install_ubuntu.sh --bundle-dir /path/to/extracted/AI-Su-dataset --include-qgis --include-local-model --production --prompt-env
```

With `--prompt-env`, paste the complete private `.env` text and finish with a line containing only `__AI_ENERGY_ENV_END__`. The installer stores it as local mode-`0600` `.env`. For unattended deployment, omit `--prompt-env` and use `--env-file /secure/path/AI-For-Energy.env` instead. Do not place secret values directly in the shell command because they can remain in shell history and process logs.

The Ubuntu installer installs Docker/Python/Node prerequisites and Tesseract with Kazakh, Russian and English language packs; generates missing secrets; restores and verifies DWH/KG; installs the packaged GIS/QGIS assets; creates a random initial administrator; and starts the loopback-bound application. Initial administrator credentials are written with mode `0600` to `.runtime/initial_admin.txt`. Access tokens and the Anthropic key remain in the server-only `.env` and are never part of Git/HF artifacts.

The install command also starts the platform. After a reboot, start the already installed platform without downloading, reinstalling, restoring data or changing the administrator:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start_platform_windows.ps1 -IncludeQgis
```

```bash
./scripts/start_platform_ubuntu.sh --include-qgis
```

These launchers read the saved `.env`, start the existing Docker data services, start AI-Su Local only when enabled, and choose the built production SPA or Vite development server from `APP_ENV`.

The private deployment snapshot is sufficient to reproduce the current application-visible state: 404,501 DWH rows, 22,767 KG triples, the generated QGIS layers/project, basin geometry, EO-derived application layers and OCR language data. The optional full source/evidence archive is for reparsing and research provenance; it is not required to start the demo.

### Manual installation and troubleshooting

#### Clone and configure

```bash
git clone https://github.com/TimurIshmurzinDS/AI-For-Energy.git
cd AI-For-Energy
python -m venv .venv
```

On Windows PowerShell:

```powershell
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements-all.txt
Copy-Item .env.example .env
```

Keep real credentials only in the ignored `.env` or a deployment secret store.

#### Start services

```powershell
docker compose --env-file .env up -d
docker compose --env-file .env -f AI-For-Energy-parser/docker-compose.dwh.yml up -d
docker compose --env-file .env -f AI-For-Energy-parser/docker-compose.graphdb.yml up -d
```

Optional QGIS WMS gateway:

```powershell
docker compose --env-file .env -f docker-compose.qgis.yml up -d
```

Start the backend:

```powershell
.\.venv\Scripts\python.exe -m backend.database.migrate --wait-seconds 60
.\.venv\Scripts\python.exe -m uvicorn backend.api:app --reload --host 127.0.0.1 --port 8000
```

Start the frontend in another terminal:

```powershell
cd frontend
npm install
npm run dev
```

#### Optional AI-Su Local v0.3.0

AI-Su Local is opt-in and requires an NVIDIA CUDA GPU, access to the private
`TimurIshmurzinDS/AI-Su-model-8b` repository, and enough disk space for the pinned
`Qwen/Qwen3-8B` base model. Use `-IncludeLocalModel`/`--include-local-model` during
automated installation. For an existing installation, set
`AI_SU_LOCAL_ENABLED=true` and `HF_TOKEN` in the ignored `.env`, then start the
isolated inference process.

Windows PowerShell:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start_ai_su_local.ps1 -Install
```

Ubuntu:

```bash
chmod +x scripts/start_ai_su_local.sh && ./scripts/start_ai_su_local.sh --install
```

Keep that process running, restart the backend, and select `AI-Su Local` in the
Agent composer. The first explicit start downloads the pinned base model and
adapter into `AI_SU_MODEL_CACHE`; normal application startup never does. The
local model receives a bounded alias-based evidence view and backend-computed
comparisons. It uses greedy generation with thinking disabled and a production
limit of 512 generated tokens; the validated user-facing answer is capped at
180 words. It cannot override the backend sufficiency decision. If inference is
unavailable or its JSON fails validation, the request receives a deterministic
backend-safe response and diagnostic metadata; an explicit local request is
never sent to Claude. This analytical prompt update is in the current source
tree; previously transferred deployment ZIPs do not include it and require a
backend image update to receive it.

#### Parser

```powershell
cd AI-For-Energy-parser
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-dwh.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-graph.txt
.\.venv\Scripts\python.exe -m src.cli --help
.\.venv\Scripts\python.exe -m src.cli production-check --strict
```

See the [parser README](AI-For-Energy-parser/README.md) before running any `apply`, `load`, or production command.

## Services and ports

| Service | Local endpoint | Configuration |
|---|---|---|
| React/Vite frontend | `http://localhost:5173` | Vite dev server |
| FastAPI backend | `http://localhost:8000` | backend launch command |
| Parser DWH PostgreSQL | `localhost:5433` | `AI-For-Energy-parser/docker-compose.dwh.yml` |
| Application PostgreSQL | `localhost:5434` | `docker-compose.yml` |
| GraphDB | `http://localhost:7201` | `AI-For-Energy-parser/docker-compose.graphdb.yml` |
| QGIS gateway | `http://localhost:8081/qgis-server/` | `docker-compose.qgis.yml` |
| AI-Su Local (optional) | `http://127.0.0.1:8010` | `scripts/start_ai_su_local.*` |

## Configuration

Start from [.env.example](.env.example). Settings cover application authentication, DWH and application databases, GraphDB, Anthropic Claude, Copernicus Data Space, and QGIS. Do not commit `.env`, API keys, passwords, database dumps, cookies, authorization headers, GraphDB licenses, or source files whose redistribution is restricted.

## Public-domain deployment

Pass `-Production`/`--production` for Digital Bridge or another public-domain host. This builds the React frontend and serves it together with `/api` from loopback port 8000; it does not run the Vite development server. Put a TLS reverse proxy in front of that single application endpoint and keep PostgreSQL, DWH, GraphDB, the local-model port and QGIS management endpoints private.

Minimum production values:

```dotenv
APP_ENV=production
REGISTRATION_ENABLED=false
SESSION_COOKIE_SECURE=true
ALLOWED_HOSTS=energy.example.kz
CORS_ORIGINS=https://energy.example.kz
FRONTEND_URL=https://energy.example.kz
PASSWORD_RESET_DEV_MODE=false
PLATFORM_ADMIN_EMAILS=admin@example.kz
```

Generate unique high-entropy values for `JWT_SECRET_KEY`, `CREDENTIAL_ENCRYPTION_KEY`, `APP_DB_PASSWORD` and `DWH_DB_PASSWORD`. Store them in a deployment secret manager or a server-only `.env` with restricted filesystem permissions, never in Git. The compose files bind PostgreSQL, DWH and GraphDB to `127.0.0.1`; keep those bindings. Only the reverse proxy should listen publicly on ports 80/443, redirect HTTP to HTTPS, apply request/body limits and rate limits to `/api/auth/*` and `/api/agent-hub/decision`, and forward the real client/protocol headers through a trusted proxy configuration.

Create the first administrator from the server console; the password is requested without echo and never appears in the process list:

```powershell
.\.venv\Scripts\python.exe scripts\create_admin.py --email admin@example.kz
```

Production mode disables API documentation automatically; public registration is controlled by `REGISTRATION_ENABLED` and must be set explicitly. Set it to `false` unless open self-registration is an intentional deployment requirement. Data ingestion and EO preview/execution require a platform administrator. Authenticated users retain read access to the shared research catalogue/DWH/KG and their own Agent conversations; if the event requires anonymous public browsing, expose only explicitly reviewed read-only endpoints through the reverse proxy rather than enabling open registration.

Before DNS cutover:

- terminate TLS with a valid certificate and enable HSTS only after HTTPS is verified;
- configure SMTP for password reset and verify that development reset URLs are absent;
- add proxy/WAF rate limiting, request-size limits and access-log redaction;
- restrict the server firewall to SSH administration and public 80/443;
- back up both PostgreSQL stores, GraphDB and immutable source manifests, then test restore;
- run the release secret scan and regression suite, rotate any credential ever committed or shared, and verify `.env` remains ignored;
- run `docker compose --env-file .env config` locally and inspect the effective port bindings without saving its secret-bearing output.

## Research model and dataset

The separately published research candidate adapts `Qwen/Qwen3-8B` with QLoRA for evidence-conditioned semantic response generation. Release v0.3.0 uses bounded aliases in the model target while the backend rebuilds authoritative identifiers deterministically. Historical research scores are not a production acceptance result for the current data. An updated production prompt was exercised on preliminary Balkhash products and returned a connected evidence-backed answer; that runtime check does not validate the satellite measurements. Earlier smoke-test limitations still apply to their recorded model and prompt versions. The optional, isolated `aisu-local` runtime never replaces backend retrieval or sufficiency logic. See [the prompt update and runtime evidence](docs/AI_SU_LOCAL_PROMPT_UPDATE_RU.md).

The model is trained to reason over supplied evidence, not to memorize authoritative hydrological facts. Research configs, builders, evaluation code, response contracts, and compact manifests live under `research/` and `scripts/`.

## Project structure

```text
backend/                 FastAPI, Agent Hub, retrieval, GIS/EO and providers
frontend/                React/Vite application
AI-For-Energy-parser/    ingestion, validation and publication pipeline
research/                datasets, contracts, configs and evaluation code
scripts/                 reproducibility, audits, exports and release tooling
tests/                   cross-component regression tests
docs/                    architecture and research documentation
qgis/                    QGIS configuration and generated local outputs
release/                 release inventory and validation artifacts
transfer/                the two final Linux ZIPs and their SHA-256 files
```

For the final Linux delivery, follow [the two-archive installation guide](docs/INSTALL_LINUX_RU.md). See [workspace layout and cleanup policy](docs/PROJECT_LAYOUT.md) for the distinction between source code, required runtime data, final packages and disposable caches. Completed transfer ZIPs are immutable: local workspace housekeeping does not modify them.

## Screenshots

The application includes Dashboard, Data Lake, DWH, Knowledge Graph, Map, Agent, Analytics, and Automation views. Public screenshots are not currently tracked; this section intentionally contains no private or broken local paths.

## Testing and reproducibility

```powershell
.\.venv\Scripts\python.exe -m pytest -q
cd frontend
npm run build
npm run test:graph
npm run test:map-relations
```

Release preparation is non-destructive:

```powershell
.\.venv\Scripts\python.exe scripts\release_inventory.py
.\.venv\Scripts\python.exe scripts\validate_release.py
```

See [architecture and research documentation](docs/PROJECT_ARCHITECTURE_AND_RESEARCH.md) and compact manifests under `research/` and `release/`.

## Source and security policy

- Secrets are provided through environment variables or a deployment secret store.
- Evidence retrieval is read-only where applicable; mutation is isolated in explicit ingestion/publication workflows.
- NISVR/qazsu.gov.kz is excluded from automated acquisition. Only manually supplied, authorized local exports may be processed.
- Source access, attribution, and redistribution restrictions are preserved. A local research asset is not automatically eligible for a public dataset.
- Repository and derived-dataset licenses remain explicit release gates; no license is inferred automatically.

## Limitations

- Open-source coverage is incomplete and uneven across stations, HPPs, waterbodies, dates, and parameters.
- Answers depend on supplied evidence and may correctly return insufficient or conflicting evidence.
- AI-Su Local is an optional production application provider on a CUDA host; Claude remains the default provider.
- Causal HPP-impact claims generally require stronger operational or quasi-experimental evidence than topology plus discharge observations.
- A full basin water balance is not available for all periods or objects.
- EO coverage depends on scene availability, cloud masking, valid geometry, and independent validation.
- Some source families may remain private because access or redistribution rights are unresolved.

## License status

`LICENSE_DECISION_REQUIRED`: a public source-code license has not yet been selected by the repository owner. The deployment snapshot and evidence archive are published only in the private Hugging Face dataset repository; this private hand-off does not grant public redistribution rights. The Qwen base model and every bundled dependency or data source retain their own terms.
# Evidence-linked assessment (2026-11-04)

Canonical plant dossiers now connect generation, capacity, workforce, tariffs and hydrology with source references and dependency edges. Explicit-unit conversion separates MW from MWh and keeps inferred ×1000 scale corrections visibly distinct. Authenticated APIs and the Analytics assessment panel support transparent hydropower and impact scenarios, with missing-data gates and national World Bank context. See [usage, units and scientific limitations](docs/LINKED_ASSESSMENT_RU.md).

