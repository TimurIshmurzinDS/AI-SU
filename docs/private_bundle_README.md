# AI-SU private offline bundle

This directory contains the complete private AI-SU transfer: source, production
Docker image, deployment snapshot, model adapter and the owner's `.env`. Keep the
directory private. GitHub and Hugging Face access is not required to start it.

Prerequisite: Docker Desktop with Linux containers and Compose v2 on Windows, or
Docker Engine with the Compose v2 plugin on Ubuntu.

Windows PowerShell:

```powershell
.\start.ps1 -Profile core
```

Ubuntu:

```bash
chmod +x start.sh
./start.sh --profile core
```

For a new Ubuntu server, the root installer validates the bundle, installs
Docker Compose when necessary, and starts the complete GraphDB/QGIS,
GFS/IFS/AIFS/ICON and Cloudflare stack:

```bash
sudo su
chmod +x deploy-linux.sh
./deploy-linux.sh
```

`deploy-linux.sh` is the production default: profile `full`, live forecast
synchronization enabled, Cloudflare Tunnel enabled, hostname `aisu.space`.
It supports Ubuntu 22.04 and 24.04 and refuses to start if `verify.py`, the
manifest, or any checksummed bundle file is missing.

Use `full` instead of `core` to add GraphDB and QGIS Server. Add `-LiveData` on
Windows or `--live-data` on Ubuntu to run scheduled GFS, IFS, AIFS and ICON synchronization;
that mode needs internet access to the official provider endpoints. The
launcher loads `ai-su-app.docker.tar`, extracts the versioned source, attaches
`AI-Su-dataset/deployment_snapshot`, and starts without rebuilding the app image.
Open `http://127.0.0.1:8000` after readiness succeeds.

To publish the Ubuntu host at `https://aisu.space`, configure the remotely
managed Cloudflare Tunnel public hostname to point to `http://app:8000`. The
private transfer bundle already carries the owner's `.env`; keep it private.
The equivalent manual launcher is:

```bash
./start.sh --profile full --live-data --cloudflare --domain aisu.space
```

The tunnel uses an outbound connection; do not expose port 8000 to the public
Internet. This mode needs Internet access to Cloudflare and may pull the pinned
`cloudflare/cloudflared` image on its first start.

Before copying, a standalone full integrity check is also available on hosts
with Python 3. The root deployer runs the same check automatically:

```powershell
python .\verify.py
```

```bash
python3 ./verify.py
```

Normal shutdown is run from the extracted `runtime/AI-For-Energy` directory with
`scripts/down.ps1` or `scripts/down.sh`. Named Docker volumes retain application,
DWH, forecast and artifact state.
