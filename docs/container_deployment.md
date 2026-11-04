# AI-SU container deployment

The supported portable deployment is one application image plus persistent PostgreSQL, DWH, artifact, model-cache and optional GraphDB/QGIS services. It does not require host Python or Node dependencies.

Canonical launchers: `scripts/up.ps1` on Windows and `scripts/up.sh` on Ubuntu.

## Supported hosts

- Windows 10/11 with current Docker Desktop using Linux containers and Compose v2.
- Ubuntu 22.04/24.04 with Docker Engine and the Compose v2 plugin.
- The private-bundle `deploy-linux.sh` launcher also accepts Ubuntu 25.10; for a non-root launch, Docker Engine and Compose v2 must already be installed and accessible to that user.
- At least 16 GB RAM and 30 GB free space for source builds; private snapshots, forecast grids, EO artifacts and local model weights require additional capacity.

## First start

Copy `.env.container.example` to `.env`. Replace all four `CHANGE_ME` values. Keep `.env` private; it is ignored by Git and is never copied into an image layer.

Windows:

```powershell
.\scripts\up.ps1 -Profile core
```

Ubuntu:

```bash
chmod +x scripts/*.sh
./scripts/up.sh --profile core
```

`core` starts the application PostgreSQL database, hydrology DWH and AI-SU SPA/API. `full` additionally starts GraphDB and the QGIS Server/gateway:

```powershell
.\scripts\up.ps1 -Profile full -SnapshotPath "D:\AI-SU data\deployment_snapshot"
```

```bash
./scripts/up.sh --profile full --snapshot "/srv/AI-SU data/deployment_snapshot"
```

The full profile requires `GRAPHDB_LICENSE_PATH` to reference an authorized local licence. The snapshot directory must contain `ai-energy-deployment-snapshot.json`; every declared file is SHA-256 checked before a restore. Existing data is never replaced implicitly. An intentional replacement requires the explicit `bootstrap --restore` recovery flow after a backup.

Forecast fields packaged in the snapshot remain readable offline. On a connected host, enable scheduled official GFS and ECMWF AIFS refresh as an explicit overlay on either application profile:

```powershell
.\scripts\up.ps1 -Profile core -LiveData
```

```bash
./scripts/up.sh --profile core --live-data
```

The `live-data` overlay applies the configured model-specific horizon and storage quota. It is deliberately not part of `core` or `full`, so an offline deployment does not repeatedly call external providers.

## Publish `aisu.space` through Cloudflare Tunnel

The Linux deployment can publish the loopback-only application through an outbound Cloudflare Tunnel. No application, database, GraphDB, or QGIS port needs to accept inbound Internet traffic.

1. Add `aisu.space` to Cloudflare and delegate the domain nameservers to Cloudflare.
2. In **Networking → Tunnels**, create a remotely managed tunnel.
3. Add the public hostname `aisu.space` with service URL `http://app:8000`. Add `www.aisu.space` as a second hostname only if it should resolve separately.
4. Copy only the tunnel token into the ignored private `.env`:

   ```dotenv
   AI_SU_PUBLIC_DOMAIN=aisu.space
   CLOUDFLARE_TUNNEL_TOKEN=eyJ...
   ```

5. Start AI-SU and the tunnel together:

   ```bash
   ./scripts/up.sh --profile core --cloudflare
   ```

For the transferred private bundle, use the equivalent one-command launcher:

```bash
./start.sh --profile core --cloudflare
```

The Linux launcher sets the production host, CORS, frontend URL and secure-cookie settings for `aisu.space`. Registration is read from `.env` and is not silently overridden: set `REGISTRATION_ENABLED=false` to keep sign-up closed. When present, `compose.local.yml` is layered on the main Compose file by the Linux launchers; it pins the tunnel to IPv4/HTTP/2, configures GraphDB storage thresholds and exposes snapshot QGIS data read-only. The token is supplied to the pinned `cloudflare/cloudflared` container through its documented `TUNNEL_TOKEN` environment variable and is not placed on its command line. Do not commit or print the token; anyone who has it can run the tunnel.

Leave Cloudflare SSL/TLS mode on **Automatic** unless the zone has a separately validated reason to pin a mode. The tunnel route intentionally uses internal HTTP (`http://app:8000`) while visitors receive HTTPS at Cloudflare's edge. Enable **Always Use HTTPS** after the hostname is healthy. Do not expose host port 8000 publicly to make the tunnel work.

## Readiness and degraded states

- `/api/health` proves the process is alive.
- `/api/ready` requires application DB, DWH, current migrations and writable artifact directories.
- `/api/ready/full` adds GraphDB and QGIS diagnostics. Optional failure returns `degraded` without falsifying core readiness.
- A first start without a private snapshot initializes empty schemas and records the missing dataset as degraded; it does not crash-loop.

The SPA is served at `http://127.0.0.1:8000`. Keep that loopback binding when using Cloudflare Tunnel. Bind to a public interface only behind a separately managed TLS reverse proxy and after setting `ALLOWED_HOSTS`, `CORS_ORIGINS`, secure cookies, registration policy and firewall rules.

## Ports and volumes

Host ports are configurable in `.env`: `AI_SU_PORT`, `APP_DB_PORT`, `DWH_DB_PORT`, `GRAPHDB_PORT`, and `QGIS_PORT`. The launchers stop before startup when a required port is occupied by another project.

Named volumes preserve application data, DWH, GraphDB, forecast/EO artifacts, tile cache and model cache. Normal shutdown is non-destructive:

```powershell
.\scripts\down.ps1
```

```bash
./scripts/down.sh
```

## Private transfer bundle and Hugging Face

The private bundle builder can include the owner-approved `.env`, source archive, separate dataset snapshot, separate model release and an optional already-built Docker image archive. It records only checksums and presence flags, never secret values:

```powershell
python scripts/build_private_container_bundle.py --env-file .env --dataset-package D:\private\AI-Su-dataset --model-release D:\private\AI-Su-model-8b-v0.3.0 --include-image
```

Model and data remain separate private Hugging Face repositories. Offline hosts can load `ai-su-app.docker.tar` with `docker load --input` and start with `-NoBuild`/`--no-build`.

A complete private bundle includes root-level `start.ps1` and `start.sh` wrappers.
They load the bundled image, extract the pinned source revision, attach the
deployment snapshot and invoke the normal launcher with build disabled. Therefore
a transferred bundle starts with one command and does not require GitHub, Hugging
Face, host Python or host Node dependencies.
