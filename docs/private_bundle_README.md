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

For a new Ubuntu server, the deployer validates the bundle, installs
Docker Compose when run as root and necessary, and starts the complete GraphDB/QGIS,
GFS/IFS/AIFS/ICON and Cloudflare stack:

```bash
chmod +x deploy-linux.sh
sudo ./deploy-linux.sh
```

If Docker and Compose are already installed and accessible to your user, run
`./deploy-linux.sh` without `sudo` instead.

`deploy-linux.sh` is the production default: profile `full`, live forecast
synchronization enabled, Cloudflare Tunnel enabled, hostname `aisu.space`.
It supports Ubuntu 22.04, 24.04 and 25.10 and refuses to start if `verify.py`, the
manifest, or any checksummed bundle file is missing.

The extracted source also carries `compose.local.yml`; it is applied by both
the application launcher and the initial-admin provisioning step when present.
The registration policy remains controlled by `.env`.

On the first clean deployment it also creates a local platform administrator.
The generated email and password are written to
`initial-admin-credentials.txt` beside the launcher with mode `0600`; the
password is never printed to the terminal. Sign in, change the password, and
then move or delete that credentials file. To choose the email explicitly:

```bash
./deploy-linux.sh --admin-email administrator@aisu.space
```

Use `full` instead of `core` to add GraphDB and QGIS Server. Add `-LiveData` on
Windows or `--live-data` on Ubuntu to run scheduled GFS, IFS, AIFS and ICON synchronization;
that mode needs internet access to the official provider endpoints. The
launcher loads `ai-su-app.docker.tar`, extracts the versioned source, attaches
`AI-Su-dataset/deployment_snapshot`, and starts without rebuilding the app image.
When present, `AI-Su-open-water-archive` is mounted read-only at the parser's
full-extent archive path. It stays outside the image/source ZIP and is accepted
by the bundle builder only when the Balkhash, Kazakhstan Ili and Ili delta jobs
have finished and their internal publication checksums verify.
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
# Локальная модель aisu-local

В комплекте с `ai-su-local.docker.tar` и каталогом `AI-Su-model-8b-v0.3.0/base` Linux-скрипт автоматически включает сервис `aisu-local`. Веса Qwen3-8B и обученный LoRA-адаптер находятся локально; Hugging Face для запуска не нужен. Требуются NVIDIA GPU и настроенный NVIDIA Container Toolkit. Скрипт проверяет доступ CUDA перед запуском; CPU-режим не предусмотрен. Первый ответ включает загрузку весов и занимает около минуты на проверенной RTX 5070 12 ГБ.

В интерфейсе ИИ-агентов обновите страницу и выберите `aisu-local`. Получение данных и проверка доказательств выполняются backend-инструментами; модель не получает произвольный доступ к записи в БД. Наличие обученной модели не заменяет проверку её ответов на актуальных данных.

