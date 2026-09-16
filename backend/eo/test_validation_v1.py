from __future__ import annotations

import json
from datetime import date

import numpy as np
import pytest
from shapely.geometry import Polygon, box, mapping

from .association import align_times, association_result, pair_observations
from .cross_store import discover_station_paths, station_observations
from .geometry import CanonicalAOI
from .geometry_registry import approve_geometry, ingest_source_geometry, load_validated_geometry
from .models import ActionType, RasterWindow
from .processing import compute_water_extent
from .raster_backend import read_aoi_window
from .service import execute_water_extent, preview_execution
from .validation import align_reference_mask, reference_metrics, threshold_sensitivity

ENTITY = "https://aiforenergy.kz/id/entity/ent_915c347133995d788ac227c7036d722d"
RIVER = "https://aiforenergy.kz/id/entity/ent_river"
STATION = "https://aiforenergy.kz/id/entity/ent_station"
AOI = mapping(box(77, 44.99, 77.01, 45))


def test_geometry_ingestion_requires_review_and_preserves_source(tmp_path):
    raw = json.dumps({"type": "Feature", "geometry": mapping(box(78.87, 43.0, 78.88, 43.01)),
                      "properties": {"name": "Bestyubinsk"}}).encode()
    root, manifests = tmp_path / "geometry", tmp_path / "manifests"
    record = ingest_source_geometry(raw, entity_iri=ENTITY, input_crs="EPSG:4326",
                                    source="https://example.org/source/bestyubinsk.geojson",
                                    identity_basis="Source feature explicitly identifies Bestyubinsk reservoir",
                                    root=root, manifest_root=manifests,
                                    entity_type_lookup=lambda _: "Reservoir")
    assert record.validity == "PENDING_REVIEW"
    assert record.area_km2 > 0
    assert load_validated_geometry(ENTITY, root=root) is None
    with pytest.raises(ValueError, match="HUMAN_IDENTITY_REVIEW"):
        approve_geometry(record.geometry_id, reviewer="", source_identity_checked=False, root=root)
    approved = approve_geometry(record.geometry_id, reviewer="scientific-reviewer",
                                source_identity_checked=True, root=root, manifest_root=manifests)
    assert approved.validity == "VALIDATED"
    assert approved.geometry_type == "Polygon"
    assert approved.provenance["source_url"].startswith("https://")
    assert load_validated_geometry(ENTITY, root=root).geometry_id == record.geometry_id
    manifest = json.loads(next(manifests.glob("*.json")).read_text(encoding="utf-8"))
    assert manifest["source_origin"] == "local_file"
    assert manifest["metadata"]["validation_status"] == "VALIDATED"


@pytest.mark.parametrize("geometry", [
    {"type": "Point", "coordinates": [77, 45]},
    mapping(Polygon([(77, 45), (77.01, 44.99), (77, 44.99), (77.01, 45), (77, 45)])),
])
def test_invalid_source_geometry_rejected(tmp_path, geometry):
    with pytest.raises(ValueError, match="INVALID_SOURCE_POLYGON"):
        ingest_source_geometry(json.dumps(geometry).encode(), entity_iri=ENTITY,
                               input_crs="EPSG:4326", source="https://example.org/a.geojson",
                               identity_basis="Source explicitly identifies the exact reservoir",
                               root=tmp_path / "geometry", manifest_root=tmp_path / "manifests",
                               entity_type_lookup=lambda _: "Reservoir")


def test_rasterio_real_cog_window_and_backend_marker(tmp_path):
    rasterio = pytest.importorskip("rasterio")
    from rasterio.transform import from_origin
    from rasterio.shutil import copy as raster_copy
    paths = {}
    for key, value, size, resolution in (("B03_10m", 3, 30, .001),
                                          ("B08_10m", 1, 30, .001),
                                          ("SCL_20m", 4, 15, .002)):
        source = tmp_path / f"{key}-source.tif"
        cog = tmp_path / f"{key}.tif"
        with rasterio.open(source, "w", driver="GTiff", width=size, height=size,
                           count=1, dtype="uint16", crs="EPSG:4326",
                           transform=from_origin(77, 45, resolution, resolution),
                           nodata=0, tiled=True, blockxsize=16, blockysize=16) as dst:
            dst.write(np.full((size, size), value, dtype="uint16"), 1)
        raster_copy(source, cog, driver="COG", compress="DEFLATE", blocksize=128)
        paths[key] = str(cog)
    small_aoi = mapping(box(77.005, 44.975, 77.015, 44.985))
    window = read_aoi_window(paths, small_aoi)
    assert window.backend == "RASTERIO"
    assert window.green.shape[0] < 30 and window.green.shape[1] < 30
    assert window.scl.shape == window.green.shape
    assert window.green_nodata == 0
    result = compute_water_extent(window, small_aoi)
    assert result.processing_backend == "RASTERIO"
    assert result.valid_pixel_ratio > 0
    assert result.spatial_resolution_m > 50


def test_rasterio_window_transforms_projected_scene_crs(tmp_path):
    rasterio = pytest.importorskip("rasterio")
    from pyproj import Transformer
    from rasterio.transform import from_origin
    lon, lat = 78.88, 43.01
    x, y = Transformer.from_crs("EPSG:4326", "EPSG:32644", always_xy=True).transform(lon, lat)
    paths = {}
    for key, value in (("B03_10m", 3), ("B08_10m", 1)):
        path = tmp_path / f"{key}.tif"
        with rasterio.open(path, "w", driver="GTiff", width=100, height=100,
                           count=1, dtype="uint16", crs="EPSG:32644",
                           transform=from_origin(x-500, y+500, 10, 10), nodata=0,
                           tiled=True, blockxsize=16, blockysize=16) as dst:
            dst.write(np.full((100, 100), value, dtype="uint16"), 1)
        paths[key] = str(path)
    window = read_aoi_window(paths, mapping(box(lon-.002, lat-.002, lon+.002, lat+.002)))
    assert window.crs == "EPSG:32644"
    assert 1 < window.green.shape[0] < 100
    assert np.all(window.green == 3)
    result = compute_water_extent(window, mapping(box(lon-.002, lat-.002, lon+.002, lat+.002)))
    assert result.area_m2 > 0 and result.processing_backend == "RASTERIO"


def _synthetic_result():
    green = np.full((10, 10), 1.0)
    nir = np.full((10, 10), 3.0)
    green[:5, :5] = 3
    nir[:5, :5] = 1
    window = RasterWindow(green, nir, (.001, 0, 77, 0, -.001, 45), "EPSG:4326")
    return window, compute_water_extent(window, AOI)


def test_reference_metrics_exact_and_threshold_grid():
    window, result = _synthetic_result()
    reference = result.water_mask.astype("uint8")
    reference[0, 0] = 0
    reference[6, 6] = 1
    metrics = reference_metrics(result, reference, source_id="manual-mask-1",
                                source_kind="MANUAL_REVIEW", reference_area_m2=result.area_m2 + 1000)
    assert metrics.precision == pytest.approx(24/25)
    assert metrics.recall == pytest.approx(24/25)
    assert metrics.f1 == pytest.approx(24/25)
    assert metrics.iou == pytest.approx(24/26)
    assert metrics.area_absolute_error_m2 == pytest.approx(1000)
    sensitivity = threshold_sensitivity(window, AOI, reference,
                                        source_id="manual-mask-1", source_kind="MANUAL_REVIEW",
                                        reference_area_m2=result.area_m2 + 1000)
    assert [row["threshold"] for row in sensitivity] == [-.1, -.05, 0, .05, .1]
    with pytest.raises(ValueError, match="INDEPENDENT_REFERENCE"):
        reference_metrics(result, reference, source_id="our-own-ndwi", source_kind="NDWI_OUTPUT",
                          reference_area_m2=result.area_m2)


def test_reference_alignment_requires_explicit_nearest_resampling():
    pytest.importorskip("rasterio")
    source = np.zeros((5, 5), dtype="uint8")
    source[0, 0] = 1
    aligned = align_reference_mask(source, source_transform=(.002, 0, 77, 0, -.002, 45),
                                   source_crs="EPSG:4326", target_transform=(.001, 0, 77, 0, -.001, 45),
                                   target_crs="EPSG:4326", target_shape=(10, 10))
    assert aligned.shape == (10, 10)
    assert aligned[:2, :2].sum() == 4


def test_temporal_alignment_pairing_and_association_guards():
    exact = align_times("2025-05-15T10:00:00Z", "2025-05-16T10:00:00Z")
    assert exact.delta_hours == 24 and exact.match_status == "MATCH"
    date_only = align_times("2025-05-15T10:00:00Z", "2025-05-16")
    assert date_only.delta_hours is None and date_only.match_status == "DATE_MATCH_TIME_UNKNOWN"
    assert align_times("2025-05-15T10:00:00Z", "2025-04-15").match_status == "OUT_OF_WINDOW"
    eo = [{"evidence_id": f"eo-{n}", "datetime": f"2025-05-{n+10:02d}T10:00:00Z", "area_m2": 100+n}
          for n in range(5)]
    dwh = [{"evidence_id": f"dwh-{n}", "datetime": f"2025-05-{n+10:02d}", "value": 2*n+1,
            "unit": "cm", "station_entity_id": "ent_station"} for n in range(5)]
    pairs, records = pair_observations(eo, dwh)
    assert len(pairs) == 5 and all(record.match_status == "DATE_MATCH_TIME_UNKNOWN" for record in records)
    insufficient = association_result(pairs[:2], reservoir_entity_id="ent_reservoir",
                                      station_entity_id="ent_station", relation_status="VALIDATED_HYDROLOGICAL_LINK")
    assert insufficient.evidence_state == "INSUFFICIENT_SAMPLE"
    assert "pearson" not in insufficient.metrics
    linked = association_result(pairs, reservoir_entity_id="ent_reservoir",
                                station_entity_id="ent_station", relation_status="VALIDATED_HYDROLOGICAL_LINK")
    assert linked.evidence_state == "COMPLETED"
    assert linked.metrics["pearson"] == pytest.approx(1)
    assert linked.metrics["spearman"] == pytest.approx(1)
    assert "CAUSAL_EFFECT" not in str(linked)
    same_river = association_result(pairs, reservoir_entity_id="ent_reservoir",
                                    station_entity_id="ent_station", relation_status="SAME_RIVER_ONLY")
    assert same_river.evidence_state == "INSUFFICIENT_LINKAGE"


def test_exact_kg_to_dwh_bridge_uses_canonical_ids(monkeypatch):
    from sqlalchemy import create_engine, text
    from . import cross_store
    graph = {
        ENTITY: {"type": "Reservoir", "properties": [{"predicate": "https://aiforenergy.kz/ontology/locatedOn", "value": RIVER}]},
        RIVER: {"type": "River", "incoming": [{"subject": STATION, "predicate_label": "LocatedOn"}]},
        STATION: {"type": "HydrologicalStation"},
    }
    monkeypatch.setattr(cross_store.analytics, "graph_entity", lambda iri: graph[iri])
    paths = discover_station_paths(ENTITY)
    assert paths[0]["station_entity_id"] == "ent_station"
    assert paths[0]["linkage_status"] == "SAME_RIVER_ONLY"
    engine = create_engine("sqlite+pysqlite:///:memory:")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE dim_parameter(parameter_id TEXT, parameter_name TEXT, canonical_unit TEXT)"))
        conn.execute(text("CREATE TABLE fact_observation(canonical_fact_id TEXT, entity_id TEXT, parameter_id TEXT, observation_date DATE, value_numeric REAL, unit TEXT)"))
        conn.execute(text("INSERT INTO dim_parameter VALUES('p1','water_level','cm')"))
        conn.execute(text("INSERT INTO fact_observation VALUES('fact-1','ent_station','p1','2025-05-15',124.0,'cm')"))
    monkeypatch.setattr(cross_store.analytics, "engine", lambda: engine)
    observations = station_observations(paths[0], date(2025, 5, 1), date(2025, 5, 31))
    assert len(observations) == 1
    assert observations[0]["station_entity_id"] == "ent_station"
    assert observations[0]["parameter"] == "water_level"


def test_live_execution_rejects_fallback_even_with_preview(monkeypatch):
    from . import service
    from .provider import normalize_item
    aoi = CanonicalAOI(ENTITY, "geom-test", AOI, 1.0, "test-source")
    monkeypatch.setattr(service, "resolve_canonical_aoi", lambda _: aoi)
    scene = normalize_item({"id": "scene-test", "collection": "sentinel-2-l2a",
                            "properties": {"datetime": "2025-05-15T10:00:00Z"},
                            "bbox": [77, 44.99, 77.01, 45], "geometry": AOI,
                            "assets": {"B03_10m": {"href": "https://eodata.dataspace.copernicus.eu/b3.tif"},
                                       "B08_10m": {"href": "https://eodata.dataspace.copernicus.eu/b8.tif"}}})
    window, _ = _synthetic_result()

    class FakeProvider:
        def healthcheck(self): return {"configured": True}
        def search_scenes(self, *args, **kwargs): return [scene]
        def fetch_aoi_window(self, *args, **kwargs): return window
        def get_scene_metadata(self, _scene): return {"datetime": scene.acquisition_datetime, "scene_id": scene.scene_id}

    preview = preview_execution(ENTITY, ActionType.SHOW_WATER_MASK, ("2025-05-15",))
    blocked = execute_water_extent(ENTITY, ActionType.SHOW_WATER_MASK, ("2025-05-15",),
                                   provider=FakeProvider(), persist=False)
    assert blocked["reason"] == "LIVE_EXECUTION_REQUIRES_OPERATOR_PREVIEW"
    with pytest.raises(RuntimeError, match="TEST_FALLBACK_FORBIDDEN"):
        execute_water_extent(ENTITY, ActionType.SHOW_WATER_MASK, ("2025-05-15",),
                             provider=FakeProvider(), persist=False, preview_id=preview["preview_id"])
