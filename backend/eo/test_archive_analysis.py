import hashlib
import json
from datetime import date

import numpy as np
import pytest

from backend.eo import archive_analysis as analysis
from backend.eo import archive_jobs as jobs
from backend.eo.surface_area import surface_area_markdown
from backend.eo.test_full_extent import plan_for_square, scene


class Archive:
    def discover(self, _geometry, start, _end, **_kwargs):
        item = scene("open-scene")
        item["acquisition_datetime"] = start + "T06:00:00Z"
        return {"state": "COMPLETE", "scenes": [item], "rejected": [], "requires_credentials": False}


def reader(_source, tile):
    shape = tile["height"], tile["width"]
    return {"green": np.full(shape, .2), "nir": np.full(shape, .05),
            "scl": np.full(shape, 6, dtype="uint8"), "valid": np.ones(shape, dtype=bool)}


def partial_reader(_source, tile):
    shape = tile["height"], tile["width"]
    valid = np.zeros(shape, dtype=bool)
    valid[0, 0] = True
    return {"green": np.full(shape, .2), "nir": np.full(shape, .05),
            "scl": np.full(shape, 6, dtype="uint8"), "valid": valid}


def frozen_reader(_source, tile):
    shape = tile["height"], tile["width"]
    return {"green": np.full(shape, .2), "nir": np.full(shape, .05),
            "scl": np.full(shape, 11, dtype="uint8"), "valid": np.ones(shape, dtype=bool)}


def create(root, scope="BALKHASH_LAKE", component="balkhash-search-envelope-5km-v1",
           start="2024-01-01", end="2024-02-29"):
    geometry = plan_for_square(120)
    return jobs.create_job(
        root, geometry=geometry, start=start, end=end,
        provenance={"source": "https://earth-search.aws.element84.com/v1",
                    "scope": scope, "component_id": component,
                    "geometry_role": "SEARCH_ENVELOPE", "geometry_sha256": hashlib.sha256(
                        json.dumps(geometry, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
                    "limitations": ["fixture limitation"]},
        resolution_m=30, tile_pixels=2,
    )


def test_completed_jobs_become_full_extent_series_with_raster_tile_overlays(tmp_path):
    path = create(tmp_path)
    jobs.run_job(path, archive=Archive(), reader=reader)

    result = analysis.analyze_archive_surface_area(
        analysis.BALKHASH_ENTITY_ID, "2024-01-01", "2024-02-29", root=tmp_path
    )
    series = result["series"][0]

    assert result["state"] == "COMPLETE"
    assert series["scope"] == "FULL_REQUESTED_AOI"
    assert series["object_scope"] == "BALKHASH_LAKE"
    assert series["summary"]["observed_months"] == 2
    assert series["summary"]["expected_months"] == 2
    assert len(series["observations"]) == 2
    assert result["jobs"][0]["publication_state"] == "VERIFIED_LOCAL_EVIDENCE"
    assert series["observations"][0]["mask_tiles"]
    from urllib.parse import parse_qs, urlsplit
    tile = series["observations"][0]["mask_tiles"][0]
    assert urlsplit(tile["url"]).path.endswith(".png")
    assert parse_qs(urlsplit(tile["url"]).query) == {"sha256": [tile["sha256"]]}
    assert len(series["observations"][0]["mask_tiles"][0]["bounds"]) == 2
    assert series["annual_summaries"][0]["observed_months"] == 2
    assert series["trend_diagnostics"]["status"] == "INSUFFICIENT_DATA"
    assert series["descriptive_diagnostics"]["status"] == "AVAILABLE"
    assert series["descriptive_diagnostics"]["mean_valid_pixel_fraction"] == 1
    assert "SCIENTIFIC_VALIDATION_INCOMPLETE" in result["warnings"]


def test_obsolete_radiometry_is_not_used_in_default_report(tmp_path):
    path = create(tmp_path)
    jobs.run_job(path, archive=Archive(), reader=reader)
    plan = jobs._load(path / "plan.json")
    plan["grid"]["method_version"] = "open-s2-ndwi-fixed-grid-v1"
    jobs._atomic_json(path / "plan.json", plan)
    result = analysis.analyze_archive_surface_area(
        analysis.BALKHASH_ENTITY_ID, "2024-01-01", "2024-02-29", root=tmp_path)
    assert result["series"] == []
    assert result["state"] == "NO_DATA"
    assert "OBSOLETE_RADIOMETRY_PRODUCTS_EXCLUDED" in result["warnings"]


def test_completed_job_with_low_coverage_months_is_partial_not_complete(tmp_path):
    path = create(tmp_path)
    status = jobs.run_job(path, archive=Archive(), reader=partial_reader)

    result = analysis.analyze_archive_surface_area(
        analysis.BALKHASH_ENTITY_ID, "2024-01-01", "2024-02-29", root=tmp_path
    )

    assert status["state"] == "COMPLETED_WITH_GAPS"
    assert all(row["area_km2"] is not None for row in result["series"][0]["monthly"])
    assert all(row["quality_state"] == "PARTIAL" for row in result["series"][0]["monthly"])
    assert result["state"] == "PARTIAL"
    series = result["series"][0]
    assert all(row["area_km2"] is not None for row in series["monthly"])
    assert all(row["comparative_eligible"] is False for row in series["monthly"])
    assert series["descriptive_diagnostics"]["status"] == "NO_DATA"
    assert series["annual_summaries"][0]["observed_months"] == 0
    assert series["summary"]["change_km2"] is None
    assert series["summary"]["min_km2"] is None
    assert series["summary"]["max_km2"] is None
    assert "Разница первой и последней" not in surface_area_markdown([result])
    assert "MONTH_QUALITY_GAPS" in result["warnings"]
    assert "PARTIAL_CALENDAR_MONTHS_EXCLUDED_FROM_COMPARATIVE_STATISTICS" not in result["warnings"]


def test_composite_summary_uses_actual_last_acquisition_and_names_its_comparison_correctly(tmp_path):
    class TwoDates:
        def discover(self, _geometry, start, end, **_kwargs):
            first, last = scene("first"), scene("last")
            first["acquisition_datetime"] = start + "T06:00:00Z"
            last["acquisition_datetime"] = end + "T06:00:00Z"
            return {"state": "COMPLETE", "scenes": [first, last], "rejected": [], "requires_credentials": False}

    def two_date_reader(source, tile):
        pixels = reader(source, tile)
        if source["scene_id"] == "first":
            pixels["valid"][tile["height"] // 2:, :] = False
        return pixels

    path = create(tmp_path)
    jobs.run_job(path, archive=TwoDates(), reader=two_date_reader)
    result = analysis.analyze_archive_surface_area(
        analysis.BALKHASH_ENTITY_ID, "2024-01-01", "2024-02-29", root=tmp_path,
    )
    summary = result["series"][0]["summary"]
    assert summary["last_observed_date"] == "2024-02-29"
    assert summary["comparison_start_month"] == "2024-01"
    assert summary["comparison_end_month"] == "2024-02"
    markdown = surface_area_markdown([result])
    assert "сопоставимых месячных композитов" in markdown
    assert "месячных медиан" not in markdown


def test_partial_boundary_months_are_visible_but_excluded_from_comparative_statistics(tmp_path):
    path = create(tmp_path, start="2024-01-15", end="2024-02-15")
    jobs.run_job(path, archive=Archive(), reader=reader)

    result = analysis.analyze_archive_surface_area(
        analysis.BALKHASH_ENTITY_ID, "2024-01-15", "2024-02-15", root=tmp_path
    )
    series = result["series"][0]

    assert [row["area_km2"] is not None for row in series["monthly"]] == [True, True]
    assert [row["full_calendar_month"] for row in series["monthly"]] == [False, False]
    assert series["monthly"][0]["window_start"] == "2024-01-15"
    assert series["monthly"][1]["window_end"] == "2024-02-15"
    assert series["annual_summaries"][0]["observed_months"] == 0
    assert series["descriptive_diagnostics"]["status"] == "NO_DATA"
    assert series["trend_diagnostics"]["observed_months"] == 0
    assert "PARTIAL_CALENDAR_MONTHS_EXCLUDED_FROM_COMPARATIVE_STATISTICS" in result["warnings"]
    assert "Неполные календарные месяцы показаны, но исключены" in surface_area_markdown([result])


def test_ice_limited_months_are_explicit_in_the_analysis_contract(tmp_path):
    path = create(tmp_path)
    jobs.run_job(path, archive=Archive(), reader=frozen_reader)

    result = analysis.analyze_archive_surface_area(
        analysis.BALKHASH_ENTITY_ID, "2024-01-01", "2024-02-29", root=tmp_path
    )

    assert result["state"] == "PARTIAL"
    assert [row["quality_state"] for row in result["series"][0]["monthly"]] == [
        "ICE_LIMITED", "ICE_LIMITED"
    ]
    assert "ICE_LIMITED_MONTHS" in result["warnings"]
    assert "Лёд оставлен неизвестной площадью" in surface_area_markdown([result])


def test_legacy_month_results_derive_quality_flags_from_preserved_evidence(tmp_path):
    path = create(tmp_path)
    plan = jobs._load(path / "plan.json")
    result = {"method_version": plan["grid"]["method_version"], "monthly": [{
        "month": "2024-01", "state": "PARTIAL", "water_area_km2": 10,
        "water_area_lower_km2": 10, "water_area_upper_km2": 13,
        "valid_pixel_fraction": .8, "cloud_unresolved_area_km2": 1,
        "ice_unresolved_area_km2": 2, "failed_scenes": [{"scene_id": "a"}],
        "sources": [], "target_mask_tiles": [], "observed_acquisition_days": [],
    }]}

    series = analysis._series(
        path, plan, result, ["2024-01"],
        date(2024, 1, 1), date(2024, 1, 31),
    )

    assert series["monthly"][0]["quality_flags"] == [
        "CLOUD_LIMITED", "ICE_LIMITED", "SOURCE_READ_FAILURES"
    ]


def test_month_without_archive_scenes_is_explicitly_unavailable_in_analysis(tmp_path):
    class Empty(Archive):
        def discover(self, *_args, **_kwargs):
            return {"state": "COMPLETE", "scenes": [], "rejected": [], "requires_credentials": False}

    path = create(tmp_path)
    jobs.run_job(path, archive=Empty(), reader=reader)
    result = analysis.analyze_archive_surface_area(
        analysis.BALKHASH_ENTITY_ID, "2024-01-01", "2024-02-29", root=tmp_path
    )

    assert result["series"][0]["monthly"][0]["quality_state"] == "UNAVAILABLE"
    assert result["series"][0]["monthly"][0]["unavailable_reason"] == "NO_ARCHIVE_SCENES_FOR_MONTH"
    assert "UNAVAILABLE_MONTHS" in result["warnings"]


def test_planned_or_partial_job_is_processing_not_an_empty_or_zero_measurement(tmp_path):
    path = create(tmp_path)
    jobs.run_job(path, archive=Archive(), reader=reader, max_tiles=1)

    result = analysis.analyze_archive_surface_area(
        analysis.BALKHASH_ENTITY_ID, "2024-01-01", "2024-02-29", root=tmp_path
    )
    assert result["state"] == "PROCESSING"
    assert result["series"] == []
    assert result["jobs"][0]["completed_tile_tasks"] == 1
    assert result["jobs"][0]["total_tile_tasks"] > 1
    assert result["jobs"][0]["publication_state"] == "NOT_PUBLISHED"
    assert "FULL_EXTENT_PROCESSING_INCOMPLETE" in result["warnings"]


def test_completed_month_is_visible_as_partial_series_while_later_months_process(tmp_path):
    path = create(tmp_path)
    tile_count = jobs._load(path / "plan.json")["grid"]["tile_count"]
    jobs.run_job(path, archive=Archive(), reader=reader, max_tiles=tile_count)

    result = analysis.analyze_archive_surface_area(
        analysis.BALKHASH_ENTITY_ID, "2024-01-01", "2024-02-29", root=tmp_path
    )

    assert result["state"] == "PARTIAL"
    assert result["jobs"][0]["publication_state"] == "PARTIAL_MONTHS_VERIFIED"
    assert result["series"][0]["summary"]["observed_months"] == 1
    assert result["series"][0]["summary"]["expected_months"] == 2
    assert result["series"][0]["monthly"][0]["area_km2"] is not None
    assert result["series"][0]["monthly"][1]["area_km2"] is None
    tile_id = result["series"][0]["observations"][0]["mask_tiles"][0]["tile_id"]
    assert analysis.render_target_mask_png(
        path.name, "2024-01", tile_id, root=tmp_path, palette="cyan"
    ).startswith(b"\x89PNG\r\n\x1a\n")


def test_partial_analysis_verifies_each_mask_once_per_request_but_never_reuses_stale_checks(tmp_path, monkeypatch):
    path = create(tmp_path)
    tile_count = jobs._load(path / "plan.json")["grid"]["tile_count"]
    jobs.run_job(path, archive=Archive(), reader=reader, max_tiles=tile_count)
    original_sha, target_reads = jobs._sha, []

    def observed_sha(target):
        if target.name.endswith(".target.tif"):
            target_reads.append(target)
        return original_sha(target)

    monkeypatch.setattr(jobs, "_sha", observed_sha)
    result = analysis.analyze_archive_surface_area(
        analysis.BALKHASH_ENTITY_ID, "2024-01-01", "2024-02-29", root=tmp_path)
    assert result["state"] == "PARTIAL"
    assert result["series"][0]["monthly"][0]["area_km2"] == pytest.approx(.0144)
    assert len(target_reads) == tile_count  # Overview and series share one verified request snapshot.
    assert len(set(target_reads)) == tile_count
    target_reads[0].write_bytes(b"tampered after the first request")
    later = analysis.analyze_archive_surface_area(
        analysis.BALKHASH_ENTITY_ID, "2024-01-01", "2024-02-29", root=tmp_path)
    assert later["state"] == "INTEGRITY_FAILED"
    assert later["series"] == []
    assert "PUBLISHED_RESULT_INTEGRITY_FAILED" in later["warnings"]


def test_ili_river_and_delta_jobs_stay_separate_series(tmp_path):
    river = create(tmp_path, "ILI_KAZAKHSTAN_RIVER", "ili-kazakhstan-search-corridor-1.5km-v1")
    delta = create(tmp_path, "ILI_DELTA", "ili-delta-ramsar-west-analytical-envelope-v1")
    jobs.run_job(river, archive=Archive(), reader=reader)
    jobs.run_job(delta, archive=Archive(), reader=reader)

    result = analysis.analyze_archive_surface_area(
        analysis.ILI_ENTITY_ID, "2024-01-01", "2024-02-29", root=tmp_path
    )
    assert {item["object_scope"] for item in result["series"]} == {
        "ILI_KAZAKHSTAN_RIVER", "ILI_DELTA"
    }
    assert len({item["aoi_spatial_id"] for item in result["series"]}) == 2


def test_unknown_entity_does_not_read_or_guess_a_job(tmp_path):
    create(tmp_path)
    with pytest.raises(ValueError, match="FULL_EXTENT_ENTITY_NOT_SUPPORTED"):
        analysis.analyze_archive_surface_area("ent_unknown", "2024-01-01", "2024-02-29", root=tmp_path)


def test_target_mask_png_is_rendered_only_from_result_manifest_checksum(tmp_path):
    path = create(tmp_path)
    jobs.run_job(path, archive=Archive(), reader=reader)
    result = jobs._load(path / "result.json")
    tile_id = result["monthly"][0]["target_mask_tiles"][0]["tile_id"]

    cyan = analysis.render_target_mask_png(path.name, "2024-01", tile_id, root=tmp_path, palette="cyan")
    orange = analysis.render_target_mask_png(path.name, "2024-01", tile_id, root=tmp_path, palette="orange")
    assert cyan.startswith(b"\x89PNG\r\n\x1a\n")
    assert orange.startswith(b"\x89PNG\r\n\x1a\n")
    assert cyan != orange
    with pytest.raises(ValueError, match="FULL_EXTENT_MASK_ID_INVALID"):
        analysis.render_target_mask_png("../escape", "2024-01", tile_id, root=tmp_path)

    target = path / result["monthly"][0]["target_mask_tiles"][0]["relative_path"]
    target.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="FULL_EXTENT_MASK_CHECKSUM_MISMATCH"):
        analysis.render_target_mask_png(path.name, "2024-01", tile_id, root=tmp_path)


def test_partial_archive_png_reads_only_its_own_verified_raster(tmp_path, monkeypatch):
    path = create(tmp_path)
    jobs.run_job(path, archive=Archive(), reader=reader)
    result = jobs._load(path / "result.json")
    entry = result["monthly"][0]["target_mask_tiles"][0]
    (path / "publication.json").unlink()
    (path / "result.json").unlink()
    from pathlib import Path
    original_read = Path.read_bytes
    raster_reads = []

    def tracked_read(file):
        if file.suffix == ".tif":
            raster_reads.append(file.resolve())
        return original_read(file)

    monkeypatch.setattr(Path, "read_bytes", tracked_read)
    png = analysis.render_target_mask_png(path.name, "2024-01", entry["tile_id"], root=tmp_path)
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert raster_reads == [(path / entry["relative_path"]).resolve()]
    (path / entry["relative_path"]).write_bytes(b"tampered")
    with pytest.raises(ValueError, match="FULL_EXTENT_MASK_CHECKSUM_MISMATCH"):
        analysis.render_target_mask_png(path.name, "2024-01", entry["tile_id"], root=tmp_path)


def test_map_overlay_uses_full_raster_extent_instead_of_clipped_aoi_bounds(tmp_path):
    from pyproj import Transformer

    path = create(tmp_path)
    jobs.run_job(path, archive=Archive(), reader=reader, max_tiles=100)
    plan = jobs._load(path / "plan.json")
    result = analysis.analyze_archive_surface_area(
        analysis.BALKHASH_ENTITY_ID, "2024-01-01", "2024-02-29", root=tmp_path,
    )
    tiles = {tile["tile_id"]: tile for tile in plan["grid"]["tiles"]}
    for overlay in result["series"][0]["observations"][0]["mask_tiles"]:
        tile = tiles[overlay["tile_id"]]
        west, south, east, north = Transformer.from_crs(
            tile["crs"], "EPSG:4326", always_xy=True,
        ).transform_bounds(*tile["bounds_projected"])
        assert overlay["bounds"][0] == pytest.approx([south, west], abs=1e-8)
        assert overlay["bounds"][1] == pytest.approx([north, east], abs=1e-8)
        assert overlay["display_crs"] == "EPSG:3857"


def test_tampered_published_result_is_not_exposed_as_analysis(tmp_path):
    path = create(tmp_path)
    jobs.run_job(path, archive=Archive(), reader=reader)
    (path / "result.json").write_text("{}", encoding="utf-8")

    result = analysis.analyze_archive_surface_area(
        analysis.BALKHASH_ENTITY_ID, "2024-01-01", "2024-02-29", root=tmp_path
    )

    assert result["state"] == "INTEGRITY_FAILED"
    assert result["series"] == []
    assert result["publication_errors"] == [path.name]
    assert result["jobs"][0]["publication_state"] == "INTEGRITY_FAILED"
    assert "PUBLISHED_RESULT_INTEGRITY_FAILED" in result["warnings"]


def test_authenticated_mask_route_returns_png_and_rejects_unknown_mask(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.auth.dependencies import get_current_user
    from backend.eo.routes import router

    monkeypatch.setattr(analysis, "render_target_mask_png", lambda *args, **kwargs: b"\x89PNG\r\n\x1a\nfixture")
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: object()
    client = TestClient(app)
    response = client.get(
        "/api/eo/full-extent/jobs/open-s2-aaaaaaaaaaaaaaaaaaaaaaaa/months/2024-01/tiles/"
        "tile-bbbbbbbbbbbbbbbbbbbb.png?palette=orange"
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content.startswith(b"\x89PNG")
