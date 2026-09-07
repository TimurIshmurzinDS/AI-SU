"""Build the generated, read-only AI Energy QGIS project with PyQGIS."""

import os
from pathlib import Path

from qgis.core import (
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsMarkerSymbol,
    QgsProject,
    QgsSingleSymbolRenderer,
    QgsVectorLayer,
)


DATA_ROOT = Path("/data/data/generated")
PROJECT_PATH = Path("/data/projects/energy_kz.qgz")
PROJECT_CRS_AUTHID = "EPSG:4326"
LAYERS = (
    ("hpp.geojson", "hydropower", "#2563eb", "triangle", 4.2),
    ("station.geojson", "stations", "#16a34a", "circle", 3.4),
    ("reservoir.geojson", "reservoirs", "#0891b2", "diamond", 3.8),
    ("river.geojson", "rivers", "#0ea5e9", "circle", 3.2),
    ("lake.geojson", "lakes", "#6366f1", "diamond", 3.6),
    ("other.geojson", "other_objects", "#64748b", "square", 3.2),
)


def build_project(*, terminate_process: bool = False):
    QgsApplication.setPrefixPath("/usr", True)
    application = QgsApplication([], False)
    application.initQgis()
    published = []
    project = None
    try:
        project = QgsProject()
        project_crs = QgsCoordinateReferenceSystem(PROJECT_CRS_AUTHID)
        project.setCrs(project_crs)
        project.setTitle("AI Energy Kazakhstan")
        project.writeEntry("WMSServiceCapabilities", "/", True)
        project.writeEntry("WMSServiceTitle", "/", "AI Energy Kazakhstan")
        project.writeEntry("WMSContactOrganization", "/", "AI-For-Energy")
        project.writeEntry("WMSCrsList", "/", ["EPSG:4326", "EPSG:3857"])

        for filename, name, color, shape, size in LAYERS:
            source = DATA_ROOT / filename
            if not source.is_file():
                continue
            layer = QgsVectorLayer(str(source), name, "ogr")
            if not layer.isValid():
                raise RuntimeError(f"Invalid GeoJSON layer: {source}")
            layer.setCrs(project_crs)
            symbol = QgsMarkerSymbol.createSimple({
                "name": shape,
                "color": color,
                "outline_color": "#ffffff",
                "outline_width": "0.55",
                "size": str(size),
            })
            layer.setRenderer(QgsSingleSymbolRenderer(symbol))
            project.addMapLayer(layer)
            published.append(name)

        if not published:
            raise RuntimeError("No non-empty generated GeoJSON layers were found.")
        PROJECT_PATH.parent.mkdir(parents=True, exist_ok=True)
        if not project.write(str(PROJECT_PATH)):
            raise RuntimeError(f"Could not write QGIS project: {PROJECT_PATH}")
        if terminate_process:
            # The pinned QGIS Server image can segfault while unloading its
            # provider libraries after an otherwise successful headless build.
            # Flush the success marker and let the short-lived container exit
            # without running the unstable native teardown path.
            print("Published QGIS layers: " + ", ".join(published), flush=True)
            os._exit(0)
        return published
    finally:
        if project is not None:
            project.clear()
        project = None
        application.exitQgis()


if __name__ == "__main__":
    build_project(terminate_process=True)
