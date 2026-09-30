# Local GraphDB license

Place the licensed GraphDB artifact at `secrets/graphdb.license` before starting
`docker-compose.graphdb.yml`. The file is intentionally ignored by Git and is
mounted read-only into the container.

Validate the local artifact without printing its contents:

```powershell
python scripts/check_graphdb_license.py
```

For deployments, provision the same path from the environment's secret store.
Do not commit or copy the license into build artifacts.
