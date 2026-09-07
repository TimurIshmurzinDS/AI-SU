AI-FOR-ENERGY — ПЕРЕДАЧА И ЗАПУСК ПРОЕКТА ЧЕРЕЗ DOCKER
Версия комплекта: 2026-09-07

======================================================================
1. ЧТО ДОЛЖНО БЫТЬ В КОМПЛЕКТЕ
======================================================================

Обязательные файлы:

1) AI-For-Energy-source.zip
   Полный монорепозиторий: backend, frontend, parser, Compose-файлы,
   конфигурационные примеры, тесты и GraphDB license. Raw/Bronze, локальные
   Excel/PDF/CSV, дампы баз и generated GIS в архив не входят.

2) DOCKER_TRANSFER_README.txt
   Этот файл.

Необязательные файлы для компьютера без доступа к Docker Hub:

3) AI-For-Energy-docker-core-images.zip
   Содержит AI-For-Energy-docker-core-images.tar с PostgreSQL 16/17,
   GraphDB 11.4.3 и nginx:alpine.

4) AI-For-Energy-docker-qgis-image.zip
   Содержит AI-For-Energy-docker-qgis-image.tar с QGIS Server 3.44.14.
   Этот архив большой и нужен только для офлайн-запуска.

Внешние ZIP нужно распаковать. Полученные Docker TAR не нужно распаковывать
обычным архиватором: их загружает команда docker load.


======================================================================
2. ТРЕБОВАНИЯ К КОМПЬЮТЕРУ ДРУГА
======================================================================

- Windows 10/11 x64;
- Docker Desktop с Linux containers и Docker Compose v2;
- Git не обязателен, если проект передается ZIP-файлом;
- Python 3.12 рекомендуется для backend и parser;
- Node.js/npm требуется для frontend;
- свободные порты 5433, 5434, 7201, 8000, 8081 и 5173;
- ориентировочно 15–20 ГБ свободного места для Docker images и containers.


======================================================================
3. РАСПАКОВКА ПРОЕКТА
======================================================================

PowerShell:

New-Item -ItemType Directory -Force C:\Projects | Out-Null
Expand-Archive .\AI-For-Energy-source.zip -DestinationPath C:\Projects -Force
Set-Location C:\Projects\AI-For-Energy

Если архив распакован в другое место, нужно перейти в его корневую папку — там
должны находиться README.md, docker-compose.yml, docker-compose.qgis.yml,
backend, frontend и AI-For-Energy-parser.


======================================================================
4. ЗАГРУЗКА DOCKER IMAGES
======================================================================

Вариант A — у компьютера есть интернет.

Ничего загружать из TAR не нужно. Compose автоматически скачает официальные
images при первом запуске. При желании можно выполнить заранее:

docker pull postgres:17
docker pull postgres:16
docker pull ontotext/graphdb:11.4.3
docker pull nginx:alpine
docker pull qgis/qgis-server:3.44.14-noble

Вариант B — компьютер работает без интернета.

Распаковать оба ZIP рядом с проектом:

Expand-Archive .\AI-For-Energy-docker-core-images.zip `
  -DestinationPath . -Force

Expand-Archive .\AI-For-Energy-docker-qgis-image.zip `
  -DestinationPath . -Force

Загрузить полученные TAR в Docker:

docker load -i .\AI-For-Energy-docker-core-images.tar
docker load -i .\AI-For-Energy-docker-qgis-image.tar

Проверка:

docker image ls


======================================================================
5. ЛОКАЛЬНАЯ КОНФИГУРАЦИЯ
======================================================================

Из корня AI-For-Energy:

Copy-Item .env.example .env

Изменить значения в .env при необходимости. Реальные API keys и пароли нельзя
отправлять обратно в Git. Файл .env уже исключен через .gitignore.

Parser имеет свои примеры конфигурации:

Copy-Item .\AI-For-Energy-parser\.env.example `
  .\AI-For-Energy-parser\.env

GraphDB license уже находится в проекте:

AI-For-Energy-parser\secrets\graphdb.license


======================================================================
6. СОЗДАНИЕ ВНЕШНИХ DOCKER-РЕСУРСОВ
======================================================================

Application PostgreSQL использует external volume, а QGIS — external network.
Создать их перед первым запуском:

docker volume create ai_energy_postgres_data

docker network inspect ai-energy-gis *> $null
if ($LASTEXITCODE -ne 0) {
    docker network create ai-energy-gis
}


======================================================================
7. ЗАПУСК КОНТЕЙНЕРОВ
======================================================================

Все команды выполняются из корня AI-For-Energy.

7.1. Application PostgreSQL:

docker compose -p ai-energy-app up -d

7.2. Аналитическая DWH PostgreSQL:

docker compose `
  -f .\AI-For-Energy-parser\docker-compose.dwh.yml `
  -p ai-energy-dwh up -d

7.3. GraphDB:

docker compose `
  -f .\AI-For-Energy-parser\docker-compose.graphdb.yml `
  -p ai-energy-graphdb up -d

7.4. QGIS Server и nginx:

docker compose `
  -f .\docker-compose.qgis.yml `
  -p ai-energy-qgis up -d

7.5. Проверка:

docker ps

Ожидаемые контейнеры:

- ai-energy-postgres;
- hydro-data-platform-dwh;
- hydro-data-platform-graphdb;
- ai-energy-qgis-server;
- ai-energy-qgis-nginx.


======================================================================
8. АДРЕСА И ПОРТЫ
======================================================================

- Application PostgreSQL: localhost:5434
- DWH PostgreSQL:         localhost:5433
- GraphDB Workbench:      http://localhost:7201
- QGIS HTTP gateway:      http://localhost:8081
- Backend API:            http://localhost:8000
- Frontend dev server:    http://localhost:5173


======================================================================
9. УСТАНОВКА И ЗАПУСК BACKEND
======================================================================

Backend пока не собран в отдельный Docker image. Он запускается локально.

Из корня AI-For-Energy:

py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-all.txt

Запуск:

python -m uvicorn backend.api:app `
  --host 127.0.0.1 `
  --port 8000 `
  --reload `
  --reload-dir backend

Swagger UI:

http://localhost:8000/docs


======================================================================
10. УСТАНОВКА И ЗАПУСК FRONTEND
======================================================================

Открыть второй PowerShell:

Set-Location C:\Projects\AI-For-Energy\frontend
npm install
npm run dev

Открыть:

http://localhost:5173


======================================================================
11. СОСТОЯНИЕ ДАННЫХ В ПЕРЕДАВАЕМОМ КОМПЛЕКТЕ
======================================================================

Комплект намеренно не содержит:

- AI-For-Energy-parser/storage (Raw/Bronze/Silver/Canonical artifacts);
- backend/data/source;
- исходные PDF, Excel и CSV;
- PostgreSQL data volumes и database dumps;
- GraphDB repository data/export;
- generated QGIS GeoJSON и energy_kz.qgz;
- frontend/node_modules и Python virtual environments.

Поэтому после первого запуска PostgreSQL и GraphDB будут пустыми.

QGIS containers можно загрузить и запустить, но полноценная карта появится
только после импорта DWH/GraphDB и генерации GIS projection. Когда данные будут
восстановлены, выполнить из корня проекта:

powershell -ExecutionPolicy Bypass `
  -File .\scripts\refresh_qgis.ps1

Без данных команда export_qgis_layers.py не сможет построить рабочие слои — это
ожидаемое поведение data-free комплекта.


======================================================================
12. ОСТАНОВКА
======================================================================

docker compose -p ai-energy-app down

docker compose `
  -f .\AI-For-Energy-parser\docker-compose.dwh.yml `
  -p ai-energy-dwh down

docker compose `
  -f .\AI-For-Energy-parser\docker-compose.graphdb.yml `
  -p ai-energy-graphdb down

docker compose `
  -f .\docker-compose.qgis.yml `
  -p ai-energy-qgis down

Команда down не удаляет named volumes, пока не добавлен флаг --volumes.


======================================================================
13. ДИАГНОСТИКА
======================================================================

Список контейнеров:

docker ps -a

Логи конкретного контейнера:

docker logs ai-energy-postgres --tail 200
docker logs hydro-data-platform-dwh --tail 200
docker logs hydro-data-platform-graphdb --tail 200
docker logs ai-energy-qgis-server --tail 200
docker logs ai-energy-qgis-nginx --tail 200

Проверка DWH:

docker exec hydro-data-platform-dwh `
  pg_isready -U hydro -d hydro_dwh

Проверка application PostgreSQL:

docker exec ai-energy-postgres `
  pg_isready -U ai_energy -d ai_energy

Если имя контейнера уже занято старым экземпляром, сначала проверить его через
docker ps -a. Не удалять volumes, если в них находятся нужные данные.


======================================================================
14. КОНТРОЛЬ ЦЕЛОСТНОСТИ АРХИВОВ
======================================================================

Если рядом находится SHA256SUMS.txt, сравнить hashes:

Get-FileHash .\AI-For-Energy-source.zip -Algorithm SHA256
Get-FileHash .\AI-For-Energy-docker-core-images.zip -Algorithm SHA256
Get-FileHash .\AI-For-Energy-docker-qgis-image.zip -Algorithm SHA256

Значения должны совпасть с SHA256SUMS.txt.
