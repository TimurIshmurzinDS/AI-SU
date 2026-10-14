#!/usr/bin/env bash
set -Eeuo pipefail

project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$project_root"

python_bin="$project_root/.venv/bin/python"
[[ -x "$python_bin" ]] || { echo "Python environment is missing: $python_bin" >&2; exit 1; }

mkdir -p qgis/data/generated qgis/projects
"$python_bin" scripts/export_qgis_layers.py
"$python_bin" scripts/export_basin_boundary.py

for name in basin_boundary semantic_relation_links energy_network_links reference_rivers reference_lakes reference_reservoirs hpp station reservoir river river_point lake other; do
  [[ -f "qgis/data/generated/$name.geojson" ]] || {
    echo "Generated layer is missing: qgis/data/generated/$name.geojson" >&2
    exit 1
  }
done

docker run --rm --entrypoint /bin/bash \
  -e QGIS_PREFIX_PATH=/usr -e QT_QPA_PLATFORM=offscreen \
  -v "$project_root/qgis:/data" \
  qgis/qgis-server:3.44.14-noble \
  -lc "python3 /data/build_project.py"

[[ -f qgis/projects/energy_kz.qgz ]] || {
  echo "QGIS project was not created" >&2
  exit 1
}
echo "QGIS project ready: $project_root/qgis/projects/energy_kz.qgz"
