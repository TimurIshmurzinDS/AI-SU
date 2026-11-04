from datetime import date
import math

import pytest

from backend.eo import surface_area as area


def product(identifier, acquired, value, *, coverage=1, checksum="zone-a", method="ndwi-v3", **updates):
    return {
        "product_id": identifier, "product_type": "SATELLITE_WATER_MASK",
        "acquisition_datetime": acquired,
        "entity": {"entity_id": "ent_balkhash", "canonical_name": "Балхаш"},
        "quality": {"processing": "USABLE", "scientific_validation": "COMPUTED_UNVALIDATED",
                    "valid_pixel_fraction": coverage, "scene_coverage_fraction": 1},
        "processing": {"method_version": method, "parameters_hash": "params-a"},
        "roles": {"analysis_zone": {"spatial_id": "zone-1", "checksum": checksum,
                                  "role": "BOUNDED_ANALYSIS_ZONE"},
                  "scene_footprint": {"scene_id": identifier},
                  "surface_area_observation": {"metric": "water_area_valid_aoi_km2", "value": value, "unit": "km2"}},
        "artifact": {"artifact_id": "eo-" + identifier},
        "provenance": {"provider": "CDSE", "source_asset_id": "asset-" + identifier},
        **updates,
    }


def test_three_year_series_keeps_missing_months_and_real_zero():
    result = area.analyze_surface_area("ent_balkhash", "2024-01-01", "2026-12-31", products=[
        product("a", "2024-01-10T00:00:00Z", 10),
        product("b", "2025-01-10T00:00:00Z", 12),
        product("c", "2026-01-10T00:00:00Z", 0),
    ])
    series = result["series"][0]
    assert len(series["monthly"]) == 36
    assert series["monthly"][1]["area_km2"] is None
    assert series["monthly"][24]["area_km2"] == 0
    assert series["summary"]["change_km2"] == -10
    assert series["summary"]["change_percent"] == -100
    assert series["summary"]["observed_months"] == 3
    assert result["state"] == "PARTIAL"
    assert series["seasonal_comparisons"][0]["change_percent"] == 20
    assert series["trend_diagnostics"]["status"] == "INSUFFICIENT_DATA"
    assert series["descriptive_diagnostics"]["status"] == "AVAILABLE"
    assert series["descriptive_diagnostics"]["observed_months"] == 3
    assert series["descriptive_diagnostics"]["interpolated_months"] == 0
    text = area.surface_area_markdown([result])
    assert "Описательная статистика наблюдаемых месяцев" in text
    assert "Пропуски не заполнены" in text
    assert "NOT_TOTAL_WATERBODY_AREA" in result["warnings"]


def test_complete_monthly_product_series_exposes_seasonally_adjusted_diagnostics():
    products = []
    for index in range(36):
        year, month = 2024 + index // 12, index % 12 + 1
        value = 1000 + 20 * math.sin(index % 12 / 12 * 2 * math.pi) + 12 * index / 12
        products.append(product(f"scene-{index}", f"{year:04d}-{month:02d}-15", value))
    series = area.analyze_surface_area(
        "ent_balkhash", "2024-01-01", "2026-12-31", products=products
    )["series"][0]
    diagnostic = series["trend_diagnostics"]
    assert diagnostic["status"] == "AVAILABLE"
    assert diagnostic["slope_km2_per_year"] == pytest.approx(12, abs=.1)
    assert diagnostic["interpolated_months"] == 0


def test_changed_aoi_and_method_are_separate_series():
    result = area.analyze_surface_area("ent_balkhash", "2024-01-01", "2026-12-31", products=[
        product("a", "2024-05-01", 10), product("b", "2025-05-01", 90, checksum="other"),
        product("c", "2026-05-01", 100, method="other"),
    ])
    assert len(result["series"]) == 3
    assert all(item["summary"]["change_km2"] is None for item in result["series"])
    assert "INCOMPARABLE_PROCESSING_GROUPS" in result["warnings"]


@pytest.mark.parametrize("value,coverage", [(None, 1), (float("nan"), 1), (-2, 1), (3, None), (3, .6)])
def test_unusable_measurements_do_not_become_trend(value, coverage):
    result = area.analyze_surface_area("ent_balkhash", "2024-01-01", "2026-12-31",
                                       products=[product("a", "2025-05-01", value, coverage=coverage)])
    assert result["state"] == "NO_DATA"
    assert result["series"] == []
    assert result["excluded"][0]["reason"]


def test_duplicate_scene_not_counted_twice_and_other_entities_excluded():
    first = product("a", "2025-05-01", 10)
    duplicate = product("b", "2025-05-01", 10)
    duplicate["roles"]["scene_footprint"]["scene_id"] = "a"
    other = product("c", "2025-05-02", 100, entity={"entity_id": "ent_other"})
    result = area.analyze_surface_area("ent_balkhash", "2025-01-01", "2025-12-31", products=[first, duplicate, other])
    assert result["series"][0]["summary"]["observation_count"] == 1


def test_overlapping_tiles_do_not_overweight_one_acquisition_day():
    rows = [product(f"tile-{index}", "2025-05-01T08:00:00Z", 10) for index in range(4)]
    rows.append(product("later", "2025-05-15T08:00:00Z", 100))
    result = area.analyze_surface_area("ent_balkhash", "2025-05-01", "2025-05-31", products=rows)
    assert result["series"][0]["monthly"][0]["area_km2"] == 55
    assert result["series"][0]["monthly"][0]["observed_days"] == 2


@pytest.mark.parametrize("entity,start,end", [("../bad", "2024-01-01", "2026-01-01"),
    ("ent_balkhash", "2026-01-01", "2024-01-01"), ("ent_balkhash", "2010-01-01", "2026-01-01")])
def test_invalid_requests_rejected(entity, start, end):
    with pytest.raises(ValueError):
        area.analyze_surface_area(entity, start, end, products=[])


def test_question_period_parsing_and_aliases():
    query = area.surface_area_request("Анализ динамики площади Балхаша и Иле за 3 года", today=date(2026, 10, 21))
    assert query == {"queries": ["Балхаш", "Или"], "start": "2023-10-21", "end": "2026-10-21"}
    assert area.surface_area_request("ГЭС на Или") is None
    explicit = area.surface_area_request("площадь Балхаша за 2023–2025 годы")
    assert explicit["start"] == "2023-01-01" and explicit["end"] == "2025-12-31"


def test_last_three_full_years_are_calendar_years_not_a_sliding_window():
    query = area.surface_area_request(
        "Покажи динамику водного зеркала озера Балқаш за последние три полных года: таблица, график и карта",
        today=date(2026, 10, 22),
    )

    assert query == {"queries": ["Балхаш"], "start": "2024-01-01", "end": "2026-12-31"}


@pytest.mark.parametrize(
    ("question", "queries"),
    [
        ("Балқаш көлінің су айдынының 2024–2026 жылдардағы өзгерісін салыстыр", ["Балхаш"]),
        ("Қазақстандағы Іле мен Іле атырауының су беті ауданын 2024–2026 жылдары талда", ["Или"]),
        ("Analyze the surface-water area trend of Lake Balkhash for 2024-2026 and add a table, chart and map", ["Балхаш"]),
        ("Compare the water extent of the Ili in Kazakhstan and its delta for 2024-2026", ["Или"]),
    ],
)
def test_supported_ru_kk_en_area_aliases_reach_the_deterministic_route(question, queries):
    request = area.surface_area_request(question, today=date(2026, 10, 22))

    assert request == {"queries": queries, "start": "2024-01-01", "end": "2026-12-31"}


def test_authenticated_api_rejects_bad_window_before_reading_products():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.eo.routes import router
    from backend.auth.dependencies import get_current_user
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: object()
    client = TestClient(app)
    response = client.get("/api/eo/surface-area-analysis", params={"entity_id": "ent_balkhash", "start": "2026-01-01", "end": "2024-01-01"})
    assert response.status_code == 400
    app.dependency_overrides.clear()
    assert client.get("/api/eo/surface-area-analysis", params={"entity_id": "ent_balkhash", "start": "2024-01-01", "end": "2026-01-01"}).status_code in {401, 403}


def test_named_request_does_not_guess_ambiguous_graph_identity(monkeypatch):
    from backend.analytics import service
    monkeypatch.setattr(service, "graph_search", lambda *args, **kwargs: {"results": [
        {"iri": area.PREFIX + "ent_a", "type": "Lake"},
        {"iri": area.PREFIX + "ent_b", "type": "Lake"},
    ]})
    attachment = area.prepare_surface_area_attachments("площадь Балхаша за 3 года")[0]
    assert attachment["state"] == "UNRESOLVED"
    assert attachment["series"] == []


def test_registered_national_alias_resolves_without_graph_name_guessing(monkeypatch):
    from backend.eo import national_registry
    from tests.test_national_open_water_registry import build, record
    registry = build([record(entity="ent_ural_kz", label="Урал в Казахстане", alias="Жайық")])
    observed = []
    monkeypatch.setattr(national_registry, "load_configured_registry", lambda: registry)
    monkeypatch.setattr(area, "analyze_surface_area", lambda entity, start, end: observed.append((entity, start, end)) or {
        "kind": "surface_area_analysis", "entity_id": entity, "label": "Урал в Казахстане",
        "start": start, "end": end, "state": "NO_DATA", "series": [], "warnings": [],
    })

    attachment = area.prepare_surface_area_attachments("Покажи площадь Жайық за 2024–2026 годы")

    assert observed == [("ent_ural_kz", "2024-01-01", "2026-12-31")]
    assert attachment[0]["entity_id"] == "ent_ural_kz"
    assert attachment[0]["state"] == "NO_DATA"


def test_two_aliases_of_one_registered_entity_do_not_duplicate_analysis(monkeypatch):
    from backend.eo import national_registry
    from tests.test_national_open_water_registry import build, record
    registry = build([record(entity="ent_ural_kz", label="Урал в Казахстане", alias="Жайық")])
    observed = []
    monkeypatch.setattr(national_registry, "load_configured_registry", lambda: registry)
    monkeypatch.setattr(area, "analyze_surface_area", lambda entity, start, end: observed.append(entity) or {
        "kind": "surface_area_analysis", "entity_id": entity, "label": "Урал в Казахстане",
        "start": start, "end": end, "state": "NO_DATA", "series": [], "warnings": [],
    })

    attachments = area.prepare_surface_area_attachments(
        "Покажи площадь Урал в Казахстане (Жайық) за 2024–2026 годы"
    )

    assert observed == ["ent_ural_kz"]
    assert len(attachments) == 1
    assert attachments[0]["entity_id"] == "ent_ural_kz"


def test_registered_ambiguous_alias_returns_candidates_without_analysis(monkeypatch):
    from backend.eo import national_registry
    from tests.test_national_open_water_registry import build, record
    registry = build([
        record(entity="ent_ural_north", label="Северный Урал", alias="Урал"),
        record(entity="ent_ural_west", label="Западный Урал", alias="Урал"),
    ])
    monkeypatch.setattr(national_registry, "load_configured_registry", lambda: registry)
    monkeypatch.setattr(area, "analyze_surface_area", lambda *args: pytest.fail("ambiguous alias must not analyze"))

    attachment = area.prepare_surface_area_attachments("Покажи площадь Урал за 2024–2026 годы")

    assert attachment[0]["state"] == "UNRESOLVED"
    assert attachment[0]["warnings"] == ["NATIONAL_ENTITY_AMBIGUOUS"]
    assert {row["entity_id"] for row in attachment[0]["candidates"]} == {"ent_ural_north", "ent_ural_west"}


def test_optional_registry_load_failure_does_not_escape_legacy_ili_chat(monkeypatch):
    from backend.eo import national_registry
    from backend.analytics import service
    monkeypatch.setattr(national_registry, "load_configured_registry",
                        lambda: (_ for _ in ()).throw(OSError("registry unavailable")))
    monkeypatch.setattr(service, "graph_search", lambda *args, **kwargs: {"results": [
        {"iri": area.PREFIX + "ent_ili", "type": "River", "label": "Или"},
    ]})
    monkeypatch.setattr(area, "analyze_surface_area", lambda entity, start, end: {
        "kind": "surface_area_analysis", "entity_id": entity, "label": "Или",
        "start": start, "end": end, "state": "NO_DATA", "series": [], "warnings": [],
    })

    attachment = area.prepare_surface_area_attachments("Покажи площадь Иле за 2024–2026")

    assert attachment[0]["entity_id"] == "ent_ili"


def test_ili_substring_match_never_resolves_shilik(monkeypatch):
    from backend.analytics import service
    monkeypatch.setattr(service, "graph_search", lambda *args, **kwargs: {"results": [
        {"iri": area.PREFIX + "ent_shilik", "type": "River", "label": "Shilik"},
    ]})
    monkeypatch.setattr(area, "analyze_surface_area", lambda *args: {"entity_id": args[0]})
    assert area.prepare_surface_area_attachments("динамика площади Иле за 3 года")[0]["state"] == "UNRESOLVED"


def test_ili_archive_result_is_exposed_as_separate_river_and_delta_attachments(monkeypatch):
    from backend.analytics import service
    monkeypatch.setattr(service, "graph_search", lambda *args, **kwargs: {"results": [{
        "iri": area.PREFIX + "ent_ili", "type": "River", "label": "Іле",
    }]})
    monkeypatch.setattr(area, "analyze_surface_area", lambda *args: {
        "kind": "surface_area_analysis", "entity_id": "ent_ili", "entity_iri": area.PREFIX + "ent_ili",
        "label": "Или и дельта", "start": "2024-01-01", "end": "2026-12-31", "state": "PARTIAL",
        "series": [
            {"series_id": "river", "object_scope": "ILI_KAZAKHSTAN_RIVER", "summary": {"missing_months": []},
             "monthly": [{"month": "2024-05", "quality_state": "COMPLETE"}]},
            {"series_id": "delta", "object_scope": "ILI_DELTA", "summary": {"missing_months": ["2026-10"]},
             "monthly": [{"month": "2026-10", "quality_state": "NO_DATA"}]},
        ],
        "jobs": [], "warnings": ["SCIENTIFIC_VALIDATION_INCOMPLETE"],
    })

    attachments = area.prepare_surface_area_attachments("Сравни площадь Иле и дельты за 2024–2026 годы")

    assert [item["label"] for item in attachments] == ["Иле в пределах Казахстана", "Дельта Иле"]
    assert [item["series"][0]["object_scope"] for item in attachments] == [
        "ILI_KAZAKHSTAN_RIVER", "ILI_DELTA",
    ]
    assert [item["state"] for item in attachments] == ["COMPLETE", "PARTIAL"]


def test_orphaned_products_cannot_become_completed_analysis():
    orphan = product("a", "2025-05-01", 10, entity={"entity_id": "ent_balkhash", "status": "ORPHANED"})
    result = area.analyze_surface_area("ent_balkhash", "2025-05-01", "2025-05-31", products=[orphan])
    assert result["state"] == "NO_DATA"
    assert result["excluded"][0]["reason"] == "CANONICAL_ENTITY_NOT_ACTIVE"


def test_geometry_endpoint_resolves_legacy_import_ids_but_rejects_another_checksum(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.eo.routes import router
    from backend.auth.dependencies import get_current_user
    from backend.gis import spatial_representations
    from backend.eo.geometry import validate_aoi
    geometry = {"type": "Polygon", "coordinates": [[[75, 45], [75.05, 45], [75.05, 45.05], [75, 45.05], [75, 45]]]}
    zone = {"geometry": geometry, "spatial_id": "spatial-a", "checksum": "checksum-a"}
    aoi = validate_aoi(area.PREFIX + "ent_balkhash", geometry, "spatial-a")
    monkeypatch.setattr(spatial_representations, "preferred_analysis_zone", lambda _: zone)
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: object()
    client = TestClient(app)
    parameters = {"entity_id": "ent_balkhash", "spatial_id": aoi.geometry_id, "checksum": aoi.geometry_id.removeprefix("geom-")}
    response = client.get("/api/eo/surface-area-analysis/geometry", params=parameters)
    assert response.status_code == 200
    assert response.json()["geometry"] == geometry
    assert client.get("/api/eo/surface-area-analysis/geometry", params={**parameters, "checksum": "wrong"}).status_code == 404


def test_full_extent_archive_job_state_takes_precedence_over_bounded_legacy_products(monkeypatch):
    from backend.eo import archive_analysis, products as product_service
    expected = {"kind": "surface_area_analysis", "state": "PROCESSING", "series": [], "jobs": [{"job_id": "job"}]}
    monkeypatch.setattr(archive_analysis, "analyze_archive_surface_area", lambda *args, **kwargs: expected)
    monkeypatch.setattr(product_service, "satellite_product_catalog", lambda **kwargs: pytest.fail("bounded fallback must not run"))
    assert area.analyze_surface_area(archive_analysis.BALKHASH_ENTITY_ID, "2024-01-01", "2024-02-01") is expected


def test_bounded_products_remain_available_when_no_full_extent_job_exists(monkeypatch):
    from backend.eo import archive_analysis, products as product_service
    monkeypatch.setattr(archive_analysis, "analyze_archive_surface_area", lambda *args, **kwargs: {
        "kind": "surface_area_analysis", "state": "NO_DATA", "series": [], "jobs": []
    })
    monkeypatch.setattr(product_service, "satellite_product_catalog", lambda **kwargs: {
        "items": [product("legacy", "2024-01-10", 10)]
    })
    result = area.analyze_surface_area("ent_balkhash", "2024-01-01", "2024-02-01")
    assert result["series"][0]["scope"] == "BOUNDED_ANALYSIS_ZONE"


def test_geometry_endpoint_serves_only_checksum_verified_full_extent_component(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.auth.dependencies import get_current_user
    from backend.eo.routes import router
    from backend.eo import aoi_registry, archive_analysis
    geometry = {"type": "Polygon", "coordinates": [[[74, 45], [75, 45], [75, 46], [74, 46], [74, 45]]]}
    component = {"component_id": "balkhash-search-v1", "object_scope": "BALKHASH_LAKE",
                 "geometry_role": "SEARCH_ENVELOPE", "geometry_sha256": "a" * 64,
                 "geometry": geometry, "limitations": ["search envelope"]}
    monkeypatch.setattr(aoi_registry, "load_registry", lambda: {"components": [component]})
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: object()
    client = TestClient(app)
    params = {"entity_id": archive_analysis.BALKHASH_ENTITY_ID,
              "spatial_id": component["component_id"], "checksum": component["geometry_sha256"]}
    response = client.get("/api/eo/surface-area-analysis/geometry", params=params)
    assert response.status_code == 200
    assert response.json()["geometry_role"] == "SEARCH_ENVELOPE"
    assert response.json()["geometry"] == geometry
    assert client.get("/api/eo/surface-area-analysis/geometry",
                      params={**params, "checksum": "b" * 64}).status_code == 404


def test_processing_markdown_reports_real_job_progress_without_inventing_area():
    text = area.surface_area_markdown([{
        "label": "Балхаш", "start": "2023-10-21", "end": "2026-10-21",
        "state": "PROCESSING", "series": [], "warnings": ["FULL_EXTENT_PROCESSING_INCOMPLETE"],
        "jobs": [{"job_id": "open-s2-a", "component_id": "balkhash-search-envelope-5km-v1",
                  "completed_tile_tasks": 1, "total_tile_tasks": 4662, "state": "PAUSED_BUDGET"}],
    }])
    assert "1 из 4662" in text
    assert "PAUSED_BUDGET" in text
    assert "Численная площадь ещё не опубликована" in text


def test_full_extent_markdown_does_not_describe_the_result_as_a_bounded_sample():
    text = area.surface_area_markdown([{
        "label": "Балхаш", "start": "2024-01-01", "end": "2024-12-31",
        "state": "PARTIAL", "warnings": [],
        "series": [{
            "aoi_spatial_id": "balkhash-search-envelope-5km-v1",
            "method_version": "sentinel-2-fixed-grid-v1",
            "scope": "FULL_REQUESTED_AOI",
            "summary": {"first_observed_date": "2024-01-10", "last_observed_date": "2024-01-10",
                        "observation_count": 1, "observed_months": 1, "expected_months": 12,
                        "min_km2": 16000, "max_km2": 16000, "change_km2": None,
                        "change_percent": None, "missing_months": ["2024-02"]},
            "seasonal_comparisons": [],
            "descriptive_diagnostics": {"status": "INSUFFICIENT_DATA"},
            "trend_diagnostics": {"status": "INSUFFICIENT_DATA", "observed_months": 1,
                                  "required_observed_months": 24},
        }],
    }])

    assert "Пространственный охват: Полностью обработана запрошенная аналитическая зона" in text
    assert "это не площадь всего физического водного объекта" in text
    assert "ограниченная выборка" not in text


def test_markdown_report_exposes_numeric_classification_slope_range():
    text = area.surface_area_markdown([{
        "label": "Иле", "start": "2023-10-21", "end": "2026-10-21",
        "state": "PARTIAL", "warnings": [],
        "series": [{
            "aoi_spatial_id": "ili-corridor-v1", "method_version": "ndwi-v2",
            "scope": "FULL_REQUESTED_AOI",
            "summary": {"first_observed_date": "2024-04-01", "last_observed_date": "2026-09-30",
                        "observation_count": 25, "observed_months": 25, "expected_months": 37,
                        "comparative_observed_months": 25, "min_km2": 400, "max_km2": 500,
                        "change_km2": -20, "change_percent": -4,
                        "comparison_start_month": "2024-04", "comparison_end_month": "2026-09",
                        "missing_months": []},
            "seasonal_comparisons": [], "descriptive_diagnostics": {"status": "INSUFFICIENT_DATA"},
            "trend_diagnostics": {"status": "AVAILABLE", "observed_months": 25,
                                  "required_observed_months": 24, "slope_km2_per_year": -12.11,
                                  "slope_ci95_low": -24.43, "slope_ci95_high": 0.20,
                                  "r_squared": 0.62, "p_value": 0.05, "kendall_tau": -0.37,
                                  "kendall_p_value": 0.01, "interpretation": "NO_SIGNIFICANT_MONOTONIC_CHANGE",
                                  "lower_bound_slope_km2_per_year": -13.79,
                                  "upper_bound_slope_km2_per_year": -12.07},
        }],
    }])

    assert "Диапазон наклона по границам классификации: -13.79…-12.07 км²/год" in text


def test_markdown_handles_a_published_series_with_no_valid_measurements():
    text = area.surface_area_markdown([{
        "label": "Балхаш", "start": "2024-01-01", "end": "2024-02-29",
        "state": "PARTIAL", "warnings": [],
        "series": [{
            "aoi_spatial_id": "balkhash-search-envelope-5km-v1",
            "method_version": "sentinel-2-fixed-grid-v1", "scope": "FULL_REQUESTED_AOI",
            "summary": {"first_observed_date": None, "last_observed_date": None,
                        "observation_count": 0, "observed_months": 0, "expected_months": 2,
                        "min_km2": None, "max_km2": None, "change_km2": None,
                        "change_percent": None, "missing_months": ["2024-01", "2024-02"]},
            "seasonal_comparisons": [],
            "descriptive_diagnostics": {"status": "NO_DATA"},
            "trend_diagnostics": {"status": "INSUFFICIENT_DATA", "observed_months": 0,
                                  "required_observed_months": 24},
        }],
    }])

    assert "Нет сопоставимых численных измерений" in text
    assert "2024-01, 2024-02" in text
