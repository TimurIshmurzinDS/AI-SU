# QGIS publication layer

This is the generated, read-only GIS publication layer. The parser remains the
source of truth; QGIS never writes to PostgreSQL DWH or GraphDB.

## Layout

- `data/generated/*.geojson` — ephemeral WGS84 snapshots from the backend map service;
- `projects/energy_kz.qgz` — generated PyQGIS project;
- `../mapshape/basin_data.shp` — исходная геометрия границы/покрытия
  Иле–Балхашского бассейна в EPSG:3857. Так как комплект не содержит DBF,
  публикуется только геометрия без недоказанных атрибутов;
- `build_project.py` — project builder run in the pinned QGIS image;
- `nginx/default.conf` — HTTP-to-FastCGI gateway.

Generated data and the project are ignored by Git and are reproducible.

## Refresh

```powershell
.\scripts\refresh_qgis.ps1
```

This exports real features, builds the project with
`qgis/qgis-server:3.44.14-noble`, starts only the QGIS services, and validates
the gateway and WMS capabilities. The image's actual internal FastCGI port is
`9993`; Nginx publishes HTTP only on `127.0.0.1:8081`.

При обновлении `basin_data.shp` автоматически преобразуется в
`qgis/data/generated/basin_boundary.geojson` (EPSG:4326) и публикуется WMS-слоем
`ile_balkhash_basin` под точечными объектами.

`semantic_relation_links` — отдельный условный линейный overlay. Он содержит
только явно утверждённые в semantic GraphDB отношения между объектами, для
которых есть source-backed representative points обоих концов. Пунктир не
является геометрией кабеля, канала, русла или иной физической инфраструктуры.
Негеопривязанная схема KEGOC не используется как геометрия трасс; если
доказанных связей нет, слой остаётся пустым.

On Windows the workflow briefly stops only `qgis-server` before the atomic
GeoJSON replacement, because OGR can hold bind-mounted files open. A `finally`
guard restores the renderer if export or project generation fails.

```powershell
docker compose -f docker-compose.qgis.yml config
docker exec ai-energy-qgis-nginx nginx -t
curl.exe http://localhost:8081/
curl.exe "http://localhost:8081/qgis-server/?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetCapabilities"
```
