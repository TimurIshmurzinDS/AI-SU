"""Build the generated, read-only AI-Su QGIS project with PyQGIS."""

import os
from pathlib import Path

from qgis.core import (
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsFillSymbol,
    QgsLineSymbol,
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
    ("river_point.geojson", "river_representative_points", "#38bdf8", "circle", 3.2),
    ("lake.geojson", "lakes", "#6366f1", "diamond", 3.6),
    ("other.geojson", "other_objects", "#64748b", "square", 3.2),
)
REFERENCE_LAYERS = (
    ("reference_rivers.geojson", "reference_rivers", "#38bdf8", "line"),
    ("reference_lakes.geojson", "reference_lakes", "#0284c7", "polygon"),
    ("reference_reservoirs.geojson", "reference_reservoirs", "#0891b2", "polygon"),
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
        project.setTitle("AI-Su Kazakhstan")
        project.writeEntry("WMSServiceCapabilities", "/", True)
        project.writeEntry("WMSServiceTitle", "/", "AI-Su Kazakhstan")
        project.writeEntry("WMSContactOrganization", "/", "AI-Su")
        project.writeEntry("WMSCrsList", "/", ["EPSG:4326", "EPSG:3857"])

        basin_source = DATA_ROOT / "basin_boundary.geojson"
        if basin_source.is_file():
            basin_layer = QgsVectorLayer(str(basin_source), "ile_balkhash_basin", "ogr")
            if not basin_layer.isValid():
                raise RuntimeError(f"Invalid basin GeoJSON layer: {basin_source}")
            basin_layer.setCrs(project_crs)
            basin_symbol = QgsFillSymbol.createSimple({
                "color": "44,165,170,24",
                "outline_color": "#2aa5aa",
                "outline_width": "0.8",
            })
            basin_layer.setRenderer(QgsSingleSymbolRenderer(basin_symbol))
            project.addMapLayer(basin_layer)
            published.append("ile_balkhash_basin")

        network_source = DATA_ROOT / "semantic_relation_links.geojson"
        if network_source.is_file():
            network_layer = QgsVectorLayer(
                str(network_source), "semantic_relation_links", "ogr"
            )
            if not network_layer.isValid():
                raise RuntimeError(f"Invalid energy network GeoJSON layer: {network_source}")
            network_layer.setCrs(project_crs)
            network_symbol = QgsLineSymbol.createSimple({
                "color": "#f59e0b",
                "width": "1.2",
                "line_style": "dash",
            })
            network_layer.setRenderer(QgsSingleSymbolRenderer(network_symbol))
            project.addMapLayer(network_layer)
            published.append("semantic_relation_links")

        for filename, name, color, geometry_kind in REFERENCE_LAYERS:
            source = DATA_ROOT / filename
            if not source.is_file():
                continue
            layer = QgsVectorLayer(str(source), name, "ogr")
            if not layer.isValid():
                raise RuntimeError(f"Invalid reference hydrography layer: {source}")
            layer.setCrs(project_crs)
            if geometry_kind == "line":
                symbol = QgsLineSymbol.createSimple({
                    "color": color, "width": "0.45", "line_style": "solid",
                })
            else:
                symbol = QgsFillSymbol.createSimple({
                    "color": color, "outline_color": "#22d3ee", "outline_width": "0.25",
                })
            layer.setRenderer(QgsSingleSymbolRenderer(symbol))
            layer.setAbstract(
                "Exact-basin source reference hydrography; not canonical application entities."
            )
            project.addMapLayer(layer)
            published.append(name)

        energy_relation_source = DATA_ROOT / "energy_network_links.geojson"
        if energy_relation_source.is_file():
            energy_relation_layer = QgsVectorLayer(
                str(energy_relation_source), "energy_evidence_relations", "ogr"
            )
            if not energy_relation_layer.isValid():
                raise RuntimeError(
                    f"Invalid semantic energy relation layer: {energy_relation_source}"
                )
            energy_relation_layer.setCrs(project_crs)
            energy_relation_symbol = QgsLineSymbol.createSimple({
                "color": "#a855f7",
                "width": "1.4",
                "line_style": "dash",
            })
            energy_relation_layer.setRenderer(
                QgsSingleSymbolRenderer(energy_relation_symbol)
            )
            energy_relation_layer.setAbstract(
                "Source-backed semantic HPP-water relations; not physical network geometry."
            )
            project.addMapLayer(energy_relation_layer)
            published.append("energy_evidence_relations")

        for filename, name, color, shape, size in LAYERS:
            source = DATA_ROOT / filename
            if not source.is_file():
                continue
            layer = QgsVectorLayer(str(source), name, "ogr")
            if not layer.isValid():
                raise RuntimeError(f"Invalid GeoJSON layer: {source}")
            layer.setCrs(project_crs)
            if filename == "river.geojson":
                symbol = QgsLineSymbol.createSimple({
                    "color": color, "width": "0.9", "line_style": "solid",
                })
            elif filename in {"lake.geojson", "reservoir.geojson"}:
                symbol = QgsFillSymbol.createSimple({
                    "color": color, "outline_color": "#ffffff", "outline_width": "0.55",
                })
            else:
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
