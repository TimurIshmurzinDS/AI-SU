from __future__ import annotations

from dataclasses import replace
import json

import httpx
import numpy as np
import pytest
from pyproj import Geod
from shapely.geometry import Point, box, mapping, shape

from backend.agent_hub.adaptive_evidence import (
    AdaptiveCrossStorePlanner, EvidenceRequirementAnalyzer, EvidenceSufficiencyController,
    EvidenceType,
)
from .actions import plan_action
from .artifacts import read_artifact, save_water_artifact
from .geometry import validate_aoi
from .models import ActionType, RasterWindow
from .processing import area_record, compare_water_extent, compute_water_extent, volume_from_area
from .provider import CopernicusDataSpaceAdapter, normalize_item, sentinel_l2a_radiometry
from .agent_bridge import collect_eo_for_agent

ENTITY = "https://aiforenergy.kz/id/entity/ent_test"
AOI = mapping(box(77.0, 44.99, 77.01, 45.0))


def scene_item(scene_id="scene-a", cloud=4):
    return {"id": scene_id, "collection": "sentinel-2-l2a",
            "properties": {"datetime": "2025-05-15T10:00:00Z", "eo:cloud_cover": cloud},
            "geometry": AOI, "bbox": [77, 44.99, 77.01, 45],
            "assets": {"B03_10m": {"href": "https://eodata.dataspace.copernicus.eu/green.tif"},
                       "B08_10m": {"href": "https://eodata.dataspace.copernicus.eu/nir.tif"},
                       "SCL_20m": {"href": "https://eodata.dataspace.copernicus.eu/scl.tif"}}}


def raster(scl=None):
    green = np.full((10, 10), 1.0)
    nir = np.full((10, 10), 3.0)
    green[:5, :5] = 3.0
    nir[:5, :5] = 1.0
    return RasterWindow(green, nir, (.001, 0, 77, 0, -.001, 45), "EPSG:4326", scl=scl)


def test_stac_normalization_ranking_and_bounded_search():
    called = []

    def handler(request):
        called.append(request)
        return httpx.Response(200, json={"features": [scene_item("cloudy", 80), scene_item("clear", 4)]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    adapter = CopernicusDataSpaceAdapter(client, enabled=True)
    scenes = adapter.search_scenes(AOI, "2025-05-01", "2025-05-31", limit=2)
    assert [scene.scene_id for scene in scenes] == ["clear", "cloudy"]
    assert called[0].url.path.endswith("/search")
    assert len(adapter.resolve_assets(scenes[0])) == 3
    with pytest.raises(ValueError, match="UNTRUSTED"):
        adapter.resolve_assets(replace(scenes[0], assets={
            **scenes[0].assets, "B03_10m": replace(scenes[0].assets["B03_10m"], href="http://localhost/private")
        }))
    with pytest.raises(ValueError):
        adapter.search_scenes(AOI, "2025-05-01", "2025-05-31", limit=100)


def test_large_aoi_uses_conservative_candidate_search_then_exact_aoi_filter():
    # A detailed circular AOI exceeds the STAC request-body limit. The corner
    # candidate is inside its envelope but does not intersect the real AOI.
    aoi = mapping(Point(77.0, 45.0).buffer(0.1, quad_segs=400))
    outside = scene_item("envelope-only")
    outside["geometry"] = mapping(box(76.9001, 44.9001, 76.9002, 44.9002))
    outside["bbox"] = list(shape(outside["geometry"]).bounds)
    inside = scene_item("true-intersection")
    inside["geometry"] = mapping(box(76.999, 44.999, 77.001, 45.001))
    inside["bbox"] = list(shape(inside["geometry"]).bounds)
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"features": [outside, inside]})

    adapter = CopernicusDataSpaceAdapter(
        httpx.Client(transport=httpx.MockTransport(handler)), enabled=True
    )
    scenes = adapter.search_scenes(aoi, "2025-05-01", "2025-05-31", limit=1)

    assert [scene.scene_id for scene in scenes] == ["true-intersection"]
    request_body = json.loads(requests[0].content)
    search_geometry = shape(request_body["intersects"])
    assert search_geometry.covers(shape(aoi))
    assert request_body["limit"] == 12
    assert len(requests) == 1


def test_sentinel_2c_and_2d_product_ids_supply_explicit_radiometry():
    for platform in ("C", "D"):
        profile = sentinel_l2a_radiometry(
            f"S2{platform}_MSIL2A_20250715T055251_N0511_R048_T43TGJ_20250715T091409"
        )
        assert profile["processing_baseline"] == 5.11
        assert profile["processing_baseline_source"] == "sentinel_product_identifier"
        assert profile["scale"] == 0.0001
        assert profile["offset"] == -0.1


def test_disabled_adapter_no_network():
    def handler(_):
        raise AssertionError("network called")
    adapter = CopernicusDataSpaceAdapter(httpx.Client(transport=httpx.MockTransport(handler)))
    assert adapter.healthcheck()["configured"] is False
    with pytest.raises(RuntimeError, match="DISABLED"):
        adapter.search_scenes(AOI, "2025-05-01", "2025-05-31")


def test_ndwi_clip_cloud_nodata_area_provenance_and_volume_guard(tmp_path):
    scl = np.full((10, 10), 4)
    scl[0, 0] = 9
    source = raster(scl)
    green = np.array(source.green)
    green[1, 1] = 0
    nir = np.array(source.nir)
    nir[1, 1] = 0
    source = replace(source, green=green, nir=nir)
    half_aoi = mapping(box(77.0, 44.995, 77.005, 45.0))
    result = compute_water_extent(source, half_aoi)
    assert result.aoi_pixels == 25
    assert result.valid_pixels == 23
    assert int(result.water_mask.sum()) == 23
    assert result.ndwi[0, 1] == pytest.approx(0.5)
    assert np.isnan(result.ndwi[0, 0])
    expected = abs(Geod(ellps="WGS84").geometry_area_perimeter(box(77, 44.995, 77.005, 45))[0])
    assert result.area_m2 < expected
    assert result.area_m2 > expected * .8
    record = area_record(result, scene_id="scene-a", aoi_id="geom-test",
                         acquired_at="2025-05-15T10:00:00Z", scl_used=True)
    assert record.operation == "WATER_EXTENT_AREA"
    assert record.parameters["quantity"] == "surface_water_area_not_volume"
    assert record.parameters["threshold"] == 0
    with pytest.raises(ValueError, match="VOLUME_REQUIRES"):
        volume_from_area(result)
    scene = normalize_item(scene_item())
    provenance = save_water_artifact(scene, ENTITY, result, record,
                                     root=tmp_path / "derived", manifest_root=tmp_path / "manifests")
    assert read_artifact(provenance["artifact_id"], root=tmp_path / "derived")["features"][0]["properties"]["area_m2"] == result.area_m2
    assert (tmp_path / "manifests" / f'{provenance["artifact_id"]}.json').exists()


def test_compare_zero_and_method_invariant():
    a = compute_water_extent(raster(), AOI, threshold=.9)
    b = compute_water_extent(raster(), AOI)
    assert a.area_m2 == 0
    assert compare_water_extent(a, a).relative_change is None
    with pytest.raises(ValueError, match="INCOMPARABLE"):
        compare_water_extent(a, b)
    c = compute_water_extent(raster(), AOI)
    comparison = compare_water_extent(c, c)
    assert comparison.delta_area_m2 == 0
    assert comparison.relative_change == 0


def test_geometry_and_action_blocking():
    with pytest.raises(ValueError, match="MISSING_GEOMETRY"):
        validate_aoi(ENTITY, {"type": "Point", "coordinates": [77, 45]}, "graph")
    assert validate_aoi(ENTITY, AOI, "graph").geometry_id.startswith("geom-")
    plan = plan_action(ENTITY, ActionType.SHOW_WATER_MASK, ("2025-05-15",),
                       geometry_id=None, blocked_reason="MISSING_GEOMETRY")
    assert plan.state == "BLOCKED"
    with pytest.raises(ValueError, match="TWO_PERIODS"):
        plan_action(ENTITY, ActionType.COMPARE_WATER_EXTENT, ("2025-05-15",), geometry_id="g")


def test_eo_routing_and_sufficiency():
    question = "Покажи спутниковый снимок и площадь водной поверхности Бестюбинского водохранилища за май 2025"
    requirements = EvidenceRequirementAnalyzer().analyze(question, {"entities": ["Бестюбинское водохранилище"]})["requirements"]
    assert {EvidenceType.ENTITY, EvidenceType.SPATIAL, EvidenceType.TEMPORAL,
            EvidenceType.EARTH_OBSERVATION, EvidenceType.NUMERIC} <= {r.type for r in requirements}
    assert [step.store.value for step in AdaptiveCrossStorePlanner().plan(question, requirements).steps] == ["graph", "eo"]
    eo_id = next(r.id for r in requirements if r.type == EvidenceType.EARTH_OBSERVATION)
    coverage = EvidenceSufficiencyController().evaluate(requirements, [],
                                                         missing_reasons={eo_id: "MISSING_GEOMETRY"})
    assert next(c for c in coverage.requirements if c.requirement_id == eo_id).reason == "MISSING_GEOMETRY"
    assert coverage.decision.value == "PARTIAL"


def test_agent_bridge_reports_missing_canonical_polygon(monkeypatch):
    from . import agent_bridge, service
    question = "Покажи спутниковые данные Бестюбинского водохранилища за май 2025"
    requirements = EvidenceRequirementAnalyzer().analyze(question, {"entities": ["Бестюбинское водохранилище"]})["requirements"]
    monkeypatch.setattr(agent_bridge.graph_service, "graph_search", lambda *_args, **_kwargs: {
        "results": [{"iri": ENTITY, "type": "Reservoir", "label": "Бестюбинское водохранилище"}]})
    monkeypatch.setattr(service, "resolve_canonical_aoi", lambda _iri: (_ for _ in ()).throw(ValueError("MISSING_GEOMETRY")))
    trace, items, missing = collect_eo_for_agent(question, {"entities": ["Бестюбинское водохранилище"]}, requirements)
    assert trace["reason"] == "MISSING_GEOMETRY"
    assert not items
    assert missing


def test_cross_store_area_and_gauge_are_distinct_requirements():
    q = "Покажи изменение площади водной поверхности водохранилища и данные уровня воды за май 2025"
    requirements = EvidenceRequirementAnalyzer().analyze(q, {"entities": ["водохранилище"]})["requirements"]
    numbers = [r.parameter for r in requirements if r.type == EvidenceType.NUMERIC]
    assert "surface_water_area" in numbers
    assert "water_level" in numbers
    assert [step.store.value for step in AdaptiveCrossStorePlanner().plan(q, requirements).steps] == ["graph", "dwh", "eo"]


def test_area_to_volume_question_routes_eo_but_not_volume_computation():
    q = "Сколько воды потеряло водохранилище, если площадь уменьшилась?"
    requirements = EvidenceRequirementAnalyzer().analyze(q, {"entities": ["водохранилище"]})["requirements"]
    assert EvidenceType.EARTH_OBSERVATION in {r.type for r in requirements}
    with pytest.raises(ValueError, match="VOLUME_REQUIRES"):
        volume_from_area(100, 80)
