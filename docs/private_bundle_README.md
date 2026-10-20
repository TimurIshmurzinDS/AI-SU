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

Use `full` instead of `core` to add GraphDB and QGIS Server. Add `-LiveData` on
Windows or `--live-data` on Ubuntu to run scheduled GFS, IFS, AIFS and ICON synchronization;
that mode needs internet access to the official provider endpoints. The
launcher loads `ai-su-app.docker.tar`, extracts the versioned source, attaches
`AI-Su-dataset/deployment_snapshot`, and starts without rebuilding the app image.
Open `http://127.0.0.1:8000` after readiness succeeds.

Before copying or first launch, an optional full integrity check is available on
hosts with Python 3:

```powershell
python .\verify.py
```

```bash
python3 ./verify.py
```

Normal shutdown is run from the extracted `runtime/AI-For-Energy` directory with
`scripts/down.ps1` or `scripts/down.sh`. Named Docker volumes retain application,
DWH, forecast and artifact state.
