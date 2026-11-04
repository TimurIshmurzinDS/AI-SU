"""Real files and raster checkpoints; only network/pixel IO is substituted."""
import hashlib
import json
import threading
import time
from datetime import date

import numpy as np
import pytest
from shapely.geometry import shape

from backend.eo import archive_jobs as jobs
from backend.eo.test_full_extent import plan_for_square, scene


class Archive:
    def __init__(self):
        self.calls = 0

    def discover(self, geometry, start, end, **_):
        self.calls += 1
        item = scene("open-scene")
        item["acquisition_datetime"] = start + "T06:00:00Z"
        return {"state": "COMPLETE", "scenes": [item], "rejected": [], "requires_credentials": False}


def reader(source, tile):
    dims = tile["height"], tile["width"]
    return {"green": np.full(dims, .2, dtype="float32"), "nir": np.full(dims, .05, dtype="float32"),
            "scl": np.full(dims, 6, dtype="uint8"), "valid": np.ones(dims, dtype=bool)}


def create(tmp_path, **kwargs):
    return jobs.create_job(tmp_path, geometry=plan_for_square(120), start="2024-01-01", end="2024-02-29",
                           provenance={"source": "test geometry", "scope": "EXPLICIT_SEARCH_AOI_NOT_WATER_BOUNDARY"},
                           resolution_m=30, tile_pixels=2, **kwargs)


def test_plan_is_offline_and_estimates_all_months_and_storage_before_execution(tmp_path):
    path = create(tmp_path)
    status = jobs.job_status(path)
    assert status["state"] == "PLANNED"
    assert status["months"] == ["2024-01", "2024-02"]
    assert status["total_tile_tasks"] >= 8
    assert status["estimated_output_bytes"] > 0
    assert not (path / "months").exists()
    assert create(tmp_path) == path  # same immutable spec, no duplicate output


def test_priority_month_is_processed_first_without_dropping_remaining_months(tmp_path):
    path = create(tmp_path)
    plan_before = (path / "plan.json").read_bytes()
    seen = []
    def record(source, tile):
        seen.append(source["acquisition_datetime"][:7])
        return reader(source, tile)
    first = jobs.run_job(path, archive=Archive(), reader=record,
                         max_tiles=1, priority_months=["2024-02"])
    assert first["state"] == "PAUSED_BUDGET"
    assert seen == ["2024-02"]
    final = jobs.run_job(path, archive=Archive(), reader=record,
                         priority_months=["2024-02", "2024-02"])
    assert final["state"] == "COMPLETE"
    assert final["months"] == ["2024-01", "2024-02"]
    assert set(seen) == {"2024-01", "2024-02"}
    assert (path / "plan.json").read_bytes() == plan_before


@pytest.mark.parametrize("priority", [["2020-01"], ["2024-99"], "2024-02", [None]])
def test_invalid_priority_does_not_change_job_or_cancellation_marker(tmp_path, priority):
    path = create(tmp_path)
    jobs.cancel_job(path)
    original_status = (path / "status.json").read_bytes()
    with pytest.raises(ValueError, match="PRIORITY_MONTH"):
        jobs.run_job(path, archive=Archive(), reader=reader,
                     priority_months=priority, resume_cancelled=True)
    assert (path / "cancel.json").exists()
    assert (path / "status.json").read_bytes() == original_status
    assert not (path / "months").exists()


def test_checked_execution_policy_prioritizes_without_changing_immutable_plan(tmp_path):
    path = create(tmp_path)
    jobs._atomic_json(path.parent / "execution-policy.json", {"priority_months": ["2024-02"]})
    seen = []
    def record(source, tile):
        seen.append(source["acquisition_datetime"][:7])
        return reader(source, tile)
    jobs.run_job(path, archive=Archive(), reader=record, max_tiles=1)
    assert seen == ["2024-02"]
    assert jobs.job_status(path)["months"] == ["2024-01", "2024-02"]


def test_obsolete_method_cannot_resume_or_remove_cancellation_marker(tmp_path):
    path = create(tmp_path)
    plan = jobs._load(path / "plan.json")
    plan["grid"]["method_version"] = "open-s2-ndwi-fixed-grid-v1"
    jobs._atomic_json(path / "plan.json", plan)
    jobs.cancel_job(path)
    with pytest.raises(ValueError, match="METHOD_VERSION_OBSOLETE"):
        jobs.run_job(path, archive=Archive(), reader=reader, resume_cancelled=True)
    assert (path / "cancel.json").exists()
    assert not (path / "months").exists()


def test_old_normalized_catalogue_is_rebuilt_from_immutable_raw_metadata(tmp_path):
    from backend.eo.test_open_archive import item
    from backend.eo.open_archive import normalize_open_scene
    path = create(tmp_path)
    raw = item()
    raw["geometry"] = json.loads(json.dumps(plan_for_square(120)))
    old = normalize_open_scene(raw)
    old["bands"]["green"]["offset"] = -.1
    old["bands"]["nir"]["offset"] = -.1
    old.pop("radiometry_policy", None)
    jobs._atomic_json(path / "months/2024-01/catalogue.json", {"state": "COMPLETE", "scenes": [old], "rejected": []})
    seen = []
    def record(source, tile):
        seen.append(source["bands"]["green"]["offset"])
        return reader(source, tile)
    jobs.run_job(path, archive=Archive(), reader=record, max_tiles=1)
    assert seen == [0]
    assert jobs._load(path / "months/2024-01/catalogue.json")["scenes"][0]["raw_metadata"] == raw


def test_resume_reuses_verified_tiles_and_complete_catalogue_after_restart(tmp_path):
    path, archive = create(tmp_path), Archive()
    first = jobs.run_job(path, archive=archive, reader=reader, max_tiles=1)
    assert first["state"] == "PAUSED_BUDGET"
    assert first["completed_tile_tasks"] == 1
    seen = []
    def record(source, tile):
        seen.append(tile["tile_id"])
        return reader(source, tile)
    final = jobs.run_job(path, archive=archive, reader=record, max_tiles=100)
    assert final["state"] == "COMPLETE"
    assert len(seen) == final["total_tile_tasks"] - 1
    assert archive.calls == 2
    report = json.loads((path / "result.json").read_text())
    assert len(report["monthly"]) == 2
    assert report["scientific_validation"] == "COMPUTED_UNVALIDATED"
    assert report["temporal_semantics"] == "TIME_WINDOW_COMPOSITE_NOT_SINGLE_DATE"
    assert all(m["valid_pixel_fraction"] == pytest.approx(1) for m in report["monthly"])


def test_completed_job_is_atomically_published_and_tampering_blocks_read(tmp_path):
    path = create(tmp_path)
    jobs.run_job(path, archive=Archive(), reader=reader)

    publication = jobs._load(path / "publication.json")
    assert publication["schema"] == "open-archive-publication/v1"
    assert publication["publication_state"] == "PUBLISHED_LOCAL_EVIDENCE"
    assert publication["result_sha256"] == jobs._sha(path / "result.json")
    assert publication["month_count"] == 2
    assert jobs.load_published_result(path)["job_id"] == path.name

    (path / "result.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="PUBLICATION_RESULT_CHECKSUM_MISMATCH"):
        jobs.load_published_result(path)


def test_transfer_verification_rejects_mask_corrupted_after_publication(tmp_path):
    path = create(tmp_path)
    jobs.run_job(path, archive=Archive(), reader=reader, max_tiles=100)
    result = jobs.load_published_result(path, verify_masks=True)
    mask = path / result["monthly"][0]["target_mask_tiles"][0]["relative_path"]
    mask.write_bytes(b"corrupted during storage")

    with pytest.raises(ValueError, match="PUBLICATION_MASK_CHECKSUM_MISMATCH"):
        jobs.load_published_result(path, verify_masks=True)


def test_spatially_complete_month_is_atomically_checkpointed_before_whole_job(tmp_path):
    path = create(tmp_path)
    plan = jobs._load(path / "plan.json")
    tile_count = plan["grid"]["tile_count"]

    status = jobs.run_job(path, archive=Archive(), reader=reader, max_tiles=tile_count)

    assert status["state"] == "PAUSED_BUDGET"
    month = jobs.load_month_result(path, "2024-01")
    assert month["month"] == "2024-01"
    assert month["publication_state"] == "COMPLETE_MONTH_LOCAL_EVIDENCE"
    assert len(month["target_mask_tiles"]) == tile_count
    assert not (path / "publication.json").exists()

    seen = []
    jobs.run_job(path, archive=Archive(), reader=lambda s, t: (seen.append(t["tile_id"]) or reader(s, t)))
    assert len(seen) == tile_count  # only the second month was processed


def test_month_result_preserves_per_tile_hashes_of_used_resampled_source_windows(tmp_path):
    path = create(tmp_path)
    plan = jobs._load(path / "plan.json")
    jobs.run_job(path, archive=Archive(), reader=reader, max_tiles=plan["grid"]["tile_count"])
    month = jobs.load_month_result(path, "2024-01")

    source = month["sources"][0]
    assert source["scene_id"] == "open-scene"
    assert source["reader_window_schema"] == "ai-su-resampled-reader-window/v1"
    windows = source["reader_windows"]
    assert len(windows) == plan["grid"]["tile_count"]
    assert {item["tile_id"] for item in windows} == {tile["tile_id"] for tile in plan["grid"]["tiles"]}
    assert all(len(item["sha256"]) == 64 for item in windows)


def test_new_job_plan_declares_reader_window_evidence_schema(tmp_path):
    path = create(tmp_path)
    plan = jobs._load(path / "plan.json")
    assert plan["reader_window_schema"] == "ai-su-resampled-reader-window/v1"


def test_fingerprint_plan_recomputes_legacy_unfingerprinted_checkpoints(tmp_path):
    path = create(tmp_path)
    plan = jobs._load(path / "plan.json")
    jobs.run_job(path, archive=Archive(), reader=reader, max_tiles=1)
    tile = plan["grid"]["tiles"][0]
    checkpoint = path / "months" / plan["months"][0] / f"{tile['tile_id']}.json"
    document = jobs._load(checkpoint)
    for source in document["summary"]["sources"]:
        source.pop("reader_window_schema", None)
        source.pop("reader_window_sha256", None)
    jobs._atomic_json(checkpoint, document)

    assert jobs.job_status(path)["completed_tile_tasks"] == 0


def test_malformed_reader_window_checkpoint_is_treated_as_incomplete(tmp_path):
    path = create(tmp_path)
    jobs.run_job(path, archive=Archive(), reader=reader, max_tiles=1)
    plan = jobs._load(path / "plan.json")
    tile = plan["grid"]["tiles"][0]
    checkpoint = path / "months" / plan["months"][0] / f"{tile['tile_id']}.json"
    document = jobs._load(checkpoint)
    document["summary"]["sources"] = ["invalid-source"]
    jobs._atomic_json(checkpoint, document)

    assert jobs.job_status(path)["completed_tile_tasks"] == 0


def test_published_source_window_fingerprints_match_tile_checkpoints(tmp_path):
    path = create(tmp_path)
    jobs.run_job(path, archive=Archive(), reader=reader, max_tiles=100)
    plan = jobs._load(path / "plan.json")
    tile = plan["grid"]["tiles"][0]
    month = plan["months"][0]
    checkpoint = path / "months" / month / f"{tile['tile_id']}.json"
    document = jobs._load(checkpoint)
    document["summary"]["sources"][0]["reader_window_sha256"] = "0" * 64
    jobs._atomic_json(checkpoint, document)

    with pytest.raises(ValueError, match="PUBLICATION_READER_WINDOW_MISMATCH"):
        jobs.load_published_result(path, verify_masks=True)


def test_corrupt_raster_checkpoint_is_recomputed_not_blindly_trusted(tmp_path):
    path = create(tmp_path)
    jobs.run_job(path, archive=Archive(), reader=reader, max_tiles=1)
    raster = next((path / "months").rglob("*.tif"))
    raster.write_bytes(b"interrupted or corrupted raster")
    seen = []
    result = jobs.run_job(path, archive=Archive(), reader=lambda s, t: (seen.append(t["tile_id"]) or reader(s, t)), max_tiles=1)
    assert len(seen) == 1
    assert result["completed_tile_tasks"] == 1
    assert raster.read_bytes()[:2] in (b"II", b"MM")


def test_explicit_repair_recomputes_only_tiles_with_failed_scene_reads(tmp_path):
    path = jobs.create_job(
        tmp_path, geometry=plan_for_square(120), start="2024-01-01", end="2024-01-31",
        provenance={"source": "test", "scope": "EXPLICIT_SEARCH_AOI_NOT_WATER_BOUNDARY"},
        resolution_m=30, tile_pixels=2,
    )
    bad_tile = jobs._load(path / "plan.json")["grid"]["tiles"][0]["tile_id"]

    def transient_failure(source, tile):
        if tile["tile_id"] == bad_tile:
            raise OSError("temporary remote read failure")
        return reader(source, tile)

    jobs.run_job(path, archive=Archive(), reader=transient_failure)
    before = jobs.load_month_result(path, "2024-01")
    assert before["failed_scenes"]

    seen = []
    jobs.run_job(
        path, archive=Archive(),
        reader=lambda source, tile: (seen.append(tile["tile_id"]) or reader(source, tile)),
        retry_failed_scenes=True,
    )
    after = jobs.load_month_result(path, "2024-01")
    assert seen == [bad_tile]
    assert after["failed_scenes"] == []
    assert after["valid_pixel_fraction"] == pytest.approx(1)


def test_repair_never_replaces_a_checkpoint_with_worse_source_failures(tmp_path):
    path = jobs.create_job(
        tmp_path, geometry=plan_for_square(120), start="2024-01-01", end="2024-01-31",
        provenance={"source": "test", "scope": "EXPLICIT_SEARCH_AOI_NOT_WATER_BOUNDARY"},
        resolution_m=30, tile_pixels=2,
    )

    class TwoScenes(Archive):
        def discover(self, geometry, start, end, **_):
            first, second = scene("first-scene"), scene("second-scene")
            first["acquisition_datetime"] = start + "T06:00:00Z"
            second["acquisition_datetime"] = start + "T07:00:00Z"
            return {"state": "COMPLETE", "scenes": [first, second], "rejected": [],
                    "requires_credentials": False}

    def one_failure(source, tile):
        if source["scene_id"] == "first-scene":
            raise OSError("temporary failure")
        return reader(source, tile)

    jobs.run_job(path, archive=TwoScenes(), reader=one_failure)
    before = jobs.load_month_result(path, "2024-01")
    tile_files = sorted((path / "months" / "2024-01").glob("tile-*.tif"))
    before_hashes = {item.name: jobs._sha(item) for item in tile_files}
    assert len(before["failed_scenes"]) == 1
    assert before["valid_pixel_fraction"] == pytest.approx(1)

    calls = []
    def total_outage(source, tile):
        calls.append((source["scene_id"], tile["tile_id"]))
        raise OSError("provider outage during repair")

    jobs.run_job(path, archive=TwoScenes(), reader=total_outage,
                 retry_failed_scenes=True)
    after = jobs.load_month_result(path, "2024-01")

    assert calls
    assert len(after["failed_scenes"]) == 1
    assert after["valid_pixel_fraction"] == pytest.approx(1)
    assert {item.name: jobs._sha(item) for item in tile_files} == before_hashes


def test_mass_scene_outage_never_publishes_a_month_and_resume_repairs_automatically(
        tmp_path, monkeypatch):
    monkeypatch.setattr("backend.eo.full_extent.time.sleep", lambda _seconds: None)
    path = jobs.create_job(
        tmp_path, geometry=plan_for_square(120), start="2024-01-01", end="2024-01-31",
        provenance={"source": "test", "scope": "EXPLICIT_SEARCH_AOI_NOT_WATER_BOUNDARY"},
        resolution_m=30, tile_pixels=2,
    )

    class FourScenes(Archive):
        def discover(self, geometry, start, end, **_):
            scenes = []
            for index in range(4):
                current = scene(f"scene-{index}")
                current["acquisition_datetime"] = f"{start}T0{index + 1}:00:00Z"
                scenes.append(current)
            return {"state": "COMPLETE", "scenes": scenes, "rejected": [],
                    "requires_credentials": False}

    def provider_outage(source, tile):
        if source["scene_id"] != "scene-3":
            raise OSError("temporary provider outage")
        return reader(source, tile)

    with pytest.raises(RuntimeError, match="ARCHIVE_MONTH_TRANSIENT_SCENE_OUTAGE"):
        jobs.run_job(path, archive=FourScenes(), reader=provider_outage)

    assert jobs.job_status(path)["state"] == "FAILED_RESUMABLE"
    assert not (path / "months" / "2024-01" / "result.json").exists()
    assert list((path / "months" / "2024-01").glob("tile-*.json"))

    repaired = jobs.run_job(path, archive=FourScenes(), reader=reader)
    assert repaired["state"] == "COMPLETE"
    assert jobs.load_month_result(path, "2024-01")["failed_scenes"] == []


def test_mass_outage_defers_month_and_processes_later_months_before_retry(tmp_path, monkeypatch):
    monkeypatch.setattr("backend.eo.full_extent.time.sleep", lambda _seconds: None)
    path = jobs.create_job(
        tmp_path, geometry=plan_for_square(120), start="2024-01-01", end="2024-02-29",
        provenance={"source": "test", "scope": "EXPLICIT_SEARCH_AOI_NOT_WATER_BOUNDARY"},
        resolution_m=30, tile_pixels=2,
    )

    class MonthlyScenes(Archive):
        def discover(self, geometry, start, end, **_):
            count = 4 if start.startswith("2024-01") else 1
            scenes = []
            for index in range(count):
                current = scene(f"{start[:7]}-scene-{index}")
                current["acquisition_datetime"] = f"{start}T0{index + 1}:00:00Z"
                scenes.append(current)
            return {"state": "COMPLETE", "scenes": scenes, "rejected": [],
                    "requires_credentials": False}

    def january_outage(source, tile):
        if source["scene_id"].startswith("2024-01") and source["scene_id"].endswith(("scene-0", "scene-1", "scene-2")):
            raise OSError("temporary provider outage")
        return reader(source, tile)

    with pytest.raises(RuntimeError, match="ARCHIVE_MONTH_TRANSIENT_SCENE_OUTAGE"):
        jobs.run_job(path, archive=MonthlyScenes(), reader=january_outage, max_tiles=100)

    assert jobs.job_status(path)["state"] == "FAILED_RESUMABLE"
    assert not (path / "months" / "2024-01" / "result.json").exists()
    assert (path / "months" / "2024-02" / "result.json").exists()
    assert jobs.load_month_result(path, "2024-02")["state"] == "COMPLETE"

    repaired = jobs.run_job(path, archive=MonthlyScenes(), reader=reader,
                            max_tiles=100, retry_failed_scenes=True)
    assert repaired["state"] == "COMPLETE"
    assert jobs.load_month_result(path, "2024-01")["failed_scenes"] == []


def test_resilient_runner_restarts_process_level_job_after_bounded_cooldown(monkeypatch):
    calls, delays = [], []

    def unstable_run(path, **kwargs):
        calls.append((path, kwargs))
        if len(calls) < 3:
            raise RuntimeError("ARCHIVE_MONTH_TRANSIENT_SCENE_OUTAGE")
        return {"state": "COMPLETE"}

    monkeypatch.setattr(jobs, "run_job", unstable_run)
    monkeypatch.setattr(jobs.time, "sleep", delays.append)

    result = jobs.run_job_resilient(
        "job", outage_retries=2, outage_backoff_seconds=5,
        max_tiles=10, workers=1, retry_failed_scenes=True,
    )

    assert result == {"state": "COMPLETE"}
    assert len(calls) == 3
    assert delays == [5, 10]


def test_cancel_and_resume_keep_completed_files_without_publishing_full_result(tmp_path):
    path = create(tmp_path)
    jobs.run_job(path, archive=Archive(), reader=reader, max_tiles=1)
    jobs.cancel_job(path)
    cancelled = jobs.run_job(path, archive=Archive(), reader=reader)
    assert cancelled["state"] == "CANCELLED"
    assert cancelled["completed_tile_tasks"] == 1
    assert not (path / "result.json").exists()
    resumed = jobs.run_job(path, archive=Archive(), reader=reader, resume_cancelled=True)
    assert resumed["state"] == "COMPLETE"


def test_plan_and_scene_manifest_tampering_are_not_reused(tmp_path):
    path = create(tmp_path)
    spec = json.loads((path / "plan.json").read_text())
    spec["threshold"] = .9
    (path / "plan.json").write_text(json.dumps(spec))
    with pytest.raises(ValueError, match="CHECKSUM"):
        jobs.run_job(path, archive=Archive(), reader=reader)


def test_output_budget_rejects_plan_before_any_processing(tmp_path):
    with pytest.raises(ValueError, match="OUTPUT_BUDGET"):
        create(tmp_path, max_output_bytes=1)
    assert not list(tmp_path.iterdir())


def test_no_data_months_are_null_not_zero_or_complete_measurements(tmp_path):
    class Empty(Archive):
        def discover(self, *_args, **_kwargs):
            return {"state": "COMPLETE", "scenes": [], "rejected": [], "requires_credentials": False}
    path = create(tmp_path)
    result = jobs.run_job(path, archive=Empty(), reader=reader)
    assert result["state"] == "COMPLETED_WITH_GAPS"
    report = json.loads((path / "result.json").read_text())
    assert all(
        m["water_area_km2"] is None
        and m["state"] == "UNAVAILABLE"
        and m["unavailable_reason"] == "NO_ARCHIVE_SCENES_FOR_MONTH"
        for m in report["monthly"]
    )


def test_running_job_cannot_be_started_concurrently(tmp_path):
    path = create(tmp_path)
    with jobs.job_lock(path):
        with pytest.raises(ValueError, match="ALREADY_RUNNING"):
            jobs.run_job(path, archive=Archive(), reader=reader)


def test_registry_component_plan_preserves_versioned_aoi_identity(tmp_path):
    geometry = plan_for_square(120)
    component = {
        "component_id": "ili-test-search-v1",
        "object_scope": "ILI_KAZAKHSTAN_RIVER",
        "geometry_role": "SEARCH_ENVELOPE",
        "geometry": geometry,
        "geometry_sha256": hashlib.sha256(json.dumps(
            geometry, sort_keys=True, separators=(",", ":")
        ).encode()).hexdigest(),
        "complete_reference_geometry": False,
        "method": "test method",
        "limitations": ["test limitation"],
        "source": {"source_url": "https://example.test/ili"},
    }
    path = jobs.create_job_from_component(
        tmp_path, component=component, start="2024-01-01", end="2024-01-31",
        resolution_m=30, tile_pixels=2,
    )
    plan = jobs._load(path / "plan.json")
    assert plan["provenance"]["component_id"] == "ili-test-search-v1"
    assert plan["provenance"]["scope"] == "ILI_KAZAKHSTAN_RIVER"
    assert plan["provenance"]["geometry_role"] == "SEARCH_ENVELOPE"
    assert shape(plan["grid"]["geometry"]).equals(shape(component["geometry"]))


def test_registry_physical_reference_is_not_used_as_change_search_envelope(tmp_path):
    component = {
        "component_id": "lake-physical-v1",
        "object_scope": "BALKHASH_LAKE",
        "geometry_role": "PHYSICAL_REFERENCE_GEOMETRY",
        "geometry": plan_for_square(120),
        "geometry_sha256": "c" * 64,
        "complete_reference_geometry": True,
        "method": "test method",
        "limitations": ["test limitation"],
        "source": {"source_url": "https://example.test/lake"},
    }
    with pytest.raises(ValueError, match="ARCHIVE_JOB_REQUIRES_ANALYTICAL_OR_SEARCH_AOI"):
        jobs.create_job_from_component(
            tmp_path, component=component, start="2024-01-01", end="2024-01-31"
        )


def test_connected_target_policy_embeds_verified_reference_seed_in_immutable_plan(tmp_path):
    geometry = plan_for_square(120)
    checksum = hashlib.sha256(json.dumps(geometry, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    reference = {
        "component_id": "lake-reference-v1", "object_scope": "BALKHASH_LAKE",
        "geometry_role": "PHYSICAL_REFERENCE_GEOMETRY", "geometry": geometry,
        "geometry_sha256": checksum, "complete_reference_geometry": True,
    }
    search = {
        **reference,
        "component_id": "lake-search-v1", "geometry_role": "SEARCH_ENVELOPE",
        "complete_reference_geometry": False,
        "analysis_policy": {
            "target_association": "CONNECTED_TO_REFERENCE_SEED",
            "reference_component_id": "lake-reference-v1",
            "reported_metric": "associated_surface_water_area",
        },
        "method": "test", "limitations": ["test"],
        "source": {"source_url": "https://example.test/lake"},
    }
    path = jobs.create_job_from_component(
        tmp_path, component=search, registry={"components": [reference, search]},
        start="2024-01-01", end="2024-01-31", resolution_m=30, tile_pixels=2,
    )
    plan = jobs._load(path / "plan.json")
    assert plan["target_association"] == "CONNECTED_TO_REFERENCE_SEED"
    assert plan["reference_seed"]["component_id"] == "lake-reference-v1"
    assert plan["reference_seed"]["geometry_sha256"] == checksum
    assert shape(plan["reference_seed"]["geometry"]).equals(shape(geometry))


def test_connected_target_job_publishes_associated_area_and_checksum_target_masks(tmp_path):
    geometry = plan_for_square(120)
    checksum = hashlib.sha256(json.dumps(geometry, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    path = jobs.create_job(
        tmp_path, geometry=geometry, start="2024-01-01", end="2024-01-31",
        provenance={"source": "test", "scope": "BALKHASH_LAKE"},
        resolution_m=30, tile_pixels=2,
        target_association="CONNECTED_TO_REFERENCE_SEED",
        reference_seed={"component_id": "lake-reference", "geometry": geometry, "geometry_sha256": checksum},
    )
    status = jobs.run_job(path, archive=Archive(), reader=reader)
    result = json.loads((path / "result.json").read_text(encoding="utf-8"))
    month = result["monthly"][0]

    assert status["state"] == "COMPLETE"
    assert month["target_association"] == "CONNECTED_TO_REFERENCE_SEED"
    assert month["water_area_km2"] == pytest.approx(month["candidate_water_area_km2"])
    assert month["excluded_disconnected_water_area_km2"] == pytest.approx(0)
    assert len(month["target_mask_tiles"]) == jobs._load(path / "plan.json")["grid"]["tile_count"]
    for item in month["target_mask_tiles"]:
        target = path / item["relative_path"]
        assert target.exists()
        assert jobs._sha(target) == item["sha256"]


def test_bounded_worker_pool_processes_distinct_tiles_and_resume_keeps_checkpoints(tmp_path):
    path = jobs.create_job(
        tmp_path, geometry=plan_for_square(180), start="2024-01-01", end="2024-01-31",
        provenance={"source": "test", "scope": "EXPLICIT_SEARCH_AOI_NOT_WATER_BOUNDARY"},
        resolution_m=30, tile_pixels=2,
    )
    lock, active, maximum, seen = threading.Lock(), 0, 0, []

    def concurrent_reader(source, tile):
        nonlocal active, maximum
        with lock:
            active += 1
            maximum = max(maximum, active)
            seen.append(tile["tile_id"])
        time.sleep(.02)
        try:
            return reader(source, tile)
        finally:
            with lock:
                active -= 1

    first = jobs.run_job(path, archive=Archive(), reader=concurrent_reader, max_tiles=3, workers=3)
    assert first["state"] == "PAUSED_BUDGET"
    assert first["completed_tile_tasks"] == 3
    assert maximum >= 2
    assert len(seen) == len(set(seen)) == 3

    before = set(seen)
    final = jobs.run_job(path, archive=Archive(), reader=concurrent_reader, max_tiles=100, workers=3)
    assert final["state"] == "COMPLETE"
    assert before.isdisjoint(set(seen[3:]))


def test_worker_count_has_a_bounded_high_throughput_limit(tmp_path):
    path = create(tmp_path)
    with pytest.raises(ValueError, match="WORKER_COUNT_INVALID"):
        jobs.run_job(path, archive=Archive(), reader=reader, workers=17)


@pytest.mark.parametrize("fail", [False, True])
def test_tile_resources_are_closed_explicitly_in_the_owning_worker(tmp_path, fail):
    from backend.eo import full_extent as full
    path = jobs.create_job(tmp_path, geometry=plan_for_square(120), start="2024-01-01", end="2024-02-29",
        provenance={"source": "resource lifecycle fixture", "scope": "EXPLICIT_SEARCH_AOI_NOT_WATER_BOUNDARY"},
        resolution_m=30, tile_pixels=2)
    opened, closed = [], []
    lock = threading.Lock()

    class Resource:
        def __init__(self):
            self.owner = threading.get_ident()
            self.closed = False
            with lock:
                opened.append(self)

        def close(self):
            assert threading.get_ident() == self.owner
            self.closed = True
            with lock:
                closed.append(self)

    def resource_reader(source, tile):
        full._cached_source("lifecycle-band", Resource, max_entries=3)
        values = reader(source, tile)
        if fail:
            values["green"] = np.ones((1, 1))
        return values

    if fail:
        with pytest.raises(ValueError, match="READER_GRID_MISMATCH"):
            jobs.run_job(path, archive=Archive(), reader=resource_reader, workers=3, max_tiles=100)
    else:
        result = jobs.run_job(path, archive=Archive(), reader=resource_reader, workers=3, max_tiles=100)
        assert result["state"] == "COMPLETE"
    assert opened and len(closed) == len(opened)
    assert all(item.closed for item in opened)
