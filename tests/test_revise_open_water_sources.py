"""Offline source-revision contracts; no network or actual measurements."""
import copy
import hashlib
import importlib

import pytest
from shapely.geometry import MultiPolygon, box, mapping

from backend.eo.archive_jobs import _encoded
from backend.eo.full_extent import METHOD_VERSION
from backend.eo.open_archive import normalize_open_scene
from backend.eo.test_open_archive import item


def module():
    return importlib.import_module("scripts.revise_open_water_sources")


def inputs():
    geometry = mapping(MultiPolygon([box(74, 45, 74.2, 45.2), box(75.8, 46.8, 76, 47)]))
    checksum = hashlib.sha256(_encoded(geometry)).hexdigest()
    plan = {"start": "2024-07-01", "end": "2024-08-31", "months": ["2024-07", "2024-08"],
        "collection": "sentinel-2-l2a", "grid": {"geometry": geometry, "geometry_sha256": checksum,
        "method_version": METHOD_VERSION}, "provenance": {"scope": "BALKHASH_LAKE"}}
    census = {"scope": "BALKHASH_LAKE", "geometry_sha256": checksum, "radiometry_candidates": [],
        "catalogue": {"state": "COMPLETE", "start": plan["start"], "end": plan["end"],
            "collection": plan["collection"], "scenes": [normalize_open_scene(item())], "rejected": []}}
    return plan, census


@pytest.mark.parametrize("change", ["cloud", "offset", "url", "geometry", "date"])
def test_same_scene_id_with_different_numerical_inputs_cannot_reuse_raster(change):
    first = normalize_open_scene(item())
    second = copy.deepcopy(first)
    if change == "cloud": second["cloud_cover"] = 4
    elif change == "offset": second["bands"]["green"]["offset"] = .1
    elif change == "url": second["bands"]["green"]["href"] += ".different"
    elif change == "geometry": second["geometry"] = mapping(box(74, 45, 75, 46))
    else: second["acquisition_datetime"] = "2024-07-30T06:00:00Z"
    assert module().numerical_inputs_equal([first], [second]) is False


def test_wrapper_only_metadata_change_preserves_numerical_equivalence():
    first = normalize_open_scene(item())
    second = copy.deepcopy(first)
    second["metadata_sha256"] = "different STAC wrapper snapshot"
    second["raw_metadata"]["links"] = [{"rel": "documentation", "href": "https://example.test/docs"}]
    assert module().numerical_inputs_equal([first], [second]) is True


def test_catalogues_partition_exact_period_and_keep_empty_month_explicit(tmp_path):
    plan, census = inputs()
    catalogues = module().revised_catalogues(plan, census, tmp_path)
    assert sorted(catalogues) == ["2024-07", "2024-08"]
    assert len(catalogues["2024-07"]["scenes"]) == 1
    assert catalogues["2024-08"]["scenes"] == []
    assert catalogues["2024-08"]["start"] == "2024-08-01"
    assert catalogues["2024-08"]["end"] == "2024-08-31"


def test_in_aoi_ambiguous_source_requires_bound_proof(tmp_path):
    plan, census = inputs()
    raw = item("ambiguous")
    raw["properties"]["earthsearch:boa_offset_applied"] = False
    census["catalogue"]["rejected"] = [{"scene_id": raw["id"], "reason": "OPEN_RADIOMETRY_VERIFICATION_REQUIRED"}]
    census["radiometry_candidates"] = [raw]
    with pytest.raises(ValueError, match="RADIOMETRY"):
        module().revised_catalogues(plan, census, tmp_path)


def test_proved_disjoint_source_is_excluded_but_invalid_footprint_is_not(tmp_path):
    plan, census = inputs()
    raw = item("outside")
    raw["properties"]["earthsearch:boa_offset_applied"] = False
    raw["geometry"] = mapping(box(74.5, 45.5, 75, 46))
    census["catalogue"]["rejected"] = [{"scene_id": raw["id"], "reason": "OPEN_RADIOMETRY_VERIFICATION_REQUIRED"}]
    census["radiometry_candidates"] = [raw]
    catalogues = module().revised_catalogues(plan, census, tmp_path)
    assert catalogues["2024-07"]["rejected"] == []
    assert catalogues["2024-07"]["excluded_outside_aoi_count"] == 1
    raw["geometry"] = {"type": "Polygon", "coordinates": []}
    with pytest.raises(ValueError, match="FOOTPRINT"):
        module().revised_catalogues(plan, census, tmp_path)


def test_incomplete_census_cannot_authorize_revision(tmp_path):
    plan, census = inputs()
    census["catalogue"]["state"] = "PARTIAL"
    with pytest.raises(ValueError, match="CENSUS"):
        module().revised_catalogues(plan, census, tmp_path)


def test_geometry_bytes_must_match_the_declared_aoi_checksum(tmp_path):
    plan, census = inputs()
    plan["grid"]["geometry"] = mapping(box(74, 45, 74.2, 45.2))
    with pytest.raises(ValueError, match="AOI"):
        module().revised_catalogues(plan, census, tmp_path)


def test_real_in_aoi_asset_rejection_remains_explicit(tmp_path):
    plan, census = inputs()
    raw = item("bad-asset")
    raw["assets"]["green"]["href"] = "https://untrusted.example/file.tif"
    census["catalogue"]["rejected"] = [{"scene_id": raw["id"], "reason": "OPEN_UNTRUSTED_OR_NON_COG_ASSET"}]
    census["other_rejected_snapshots"] = [raw]
    monthly = module().revised_catalogues(plan, census, tmp_path)["2024-07"]
    assert len(monthly["rejected"]) == 1
    assert monthly["rejected"][0]["reason"] == "OPEN_UNTRUSTED_OR_NON_COG_ASSET"
    assert monthly["rejected"][0]["raw_metadata"] == raw


def test_rejection_without_a_source_footprint_cannot_disappear(tmp_path):
    plan, census = inputs()
    census["catalogue"]["rejected"] = [{"scene_id": "missing", "reason": "OPEN_UNTRUSTED_OR_NON_COG_ASSET"}]
    with pytest.raises(ValueError, match="FOOTPRINT_MISSING"):
        module().revised_catalogues(plan, census, tmp_path)


def test_impossible_geographic_coordinates_cannot_be_excluded_as_disjoint(tmp_path):
    plan, census = inputs()
    census["catalogue"]["scenes"][0]["raw_metadata"]["geometry"] = mapping(box(190, 45, 191, 46))
    with pytest.raises(ValueError, match="FOOTPRINT"):
        module().revised_catalogues(plan, census, tmp_path)


def revision_fixture(root, *, process=True, ice=False):
    """111 tiny raster outcomes; synthetic pixels, genuine archive contracts."""
    from backend.eo import archive_jobs as jobs
    from backend.eo.test_archive_jobs import reader
    from tests.test_open_water_addon import fixture
    registry, paths = fixture(root, process=False)
    census_root, proof = root / "census", root / "proof"

    class Archive:
        def discover(self, geometry, start, end, **kwargs):
            raw = item("scene-" + start[:7])
            raw["geometry"] = geometry
            raw["properties"]["datetime"] = start + "T06:00:00Z"
            return {"state": "COMPLETE", "scenes": [normalize_open_scene(raw)], "rejected": []}

    def pixels(source, tile):
        result = reader(source, tile)
        if ice:
            result["scl"][:] = 11
        return result

    for path in paths:
        plan = jobs._load(path / "plan.json")
        scenes = []
        for month in plan["months"]:
            scenes.extend(Archive().discover(plan["grid"]["geometry"], max(plan["start"], month + "-01"), month + "-28")["scenes"])
        jobs._atomic_json(census_root / (path.name + ".json"), {
            "scope": plan["provenance"]["scope"], "geometry_sha256": plan["grid"]["geometry_sha256"],
            "radiometry_candidates": [], "catalogue": {"state": "COMPLETE", "start": plan["start"],
            "end": plan["end"], "collection": plan["collection"], "scenes": scenes, "rejected": []}})
        if process:
            jobs.run_job(path, archive=Archive(), reader=pixels)
    jobs._atomic_json(census_root / "manifest.json", {"discovery_state": "COMPLETE", "scopes": [
        {"job_id": p.name, "scope": jobs._load(p / "plan.json")["provenance"]["scope"], "state": "COMPLETE"} for p in paths]})
    # Provider-explicit harmonized COG fixtures need no ambiguous-source proofs.
    jobs._atomic_json(proof / "inventory.json", {"schema": "earth-search-radiometry-inventory/v1", "scenes": []})
    jobs._atomic_json(proof / "manifest.json", {"schema": "earth-search-radiometry-registry/v1",
        "state": "COMPLETE", "expected_scenes": 0, "verified_scenes": 0, "failed_scenes": 0,
        "pending_scenes": 0, "failures": [], "records": [], "inventory_sha256": jobs._sha(proof / "inventory.json")})
    return registry, paths, census_root, proof


def test_copied_revision_resets_only_changed_numerical_month_and_preserves_source(tmp_path):
    from backend.eo import archive_jobs as jobs
    root, target = tmp_path / "s", tmp_path / "t"
    registry, paths, census, proof = revision_fixture(root)
    changed_month = "2024-05"
    document = jobs._load(census / (paths[0].name + ".json"))
    for scene in document["catalogue"]["scenes"]:
        if scene["acquisition_datetime"].startswith(changed_month):
            scene["raw_metadata"]["properties"]["eo:cloud_cover"] = 19
    jobs._atomic_json(census / (paths[0].name + ".json"), document)
    before = {p.relative_to(root).as_posix(): jobs._sha(p) for p in root.rglob("*") if p.is_file() and p.name != ".worker.lock"}
    receipt = module().prepare_revision(root, target, census, proof, registry=registry)
    assert receipt["reused_months"] == 110
    assert receipt["reset_months"] == [{"job_id": paths[0].name, "month": changed_month}]
    assert receipt["numeric_audit"]["checked_months"] == 110
    assert not (target / paths[0].name / "months" / changed_month / "result.json").exists()
    assert not list((target / paths[0].name / "months" / changed_month).glob("*.tif"))
    for path in paths:
        assert jobs._load(target / path.name / "plan.json") == jobs._load(path / "plan.json")
        assert not (target / path.name / "publication.json").exists()
        assert not (target / path.name / "result.json").exists()
        for original in path.rglob("*.tif"):
            if path == paths[0] and original.parent.name == changed_month:
                continue
            copied = target / original.relative_to(root)
            assert jobs._sha(copied) == jobs._sha(original)
            assert not copied.samefile(original)
    assert before == {p.relative_to(root).as_posix(): jobs._sha(p) for p in root.rglob("*") if p.is_file() and p.name != ".worker.lock"}


@pytest.mark.parametrize("ice", [False, True])
def test_metadata_only_correction_retains_masks_and_real_quality(tmp_path, ice):
    from backend.eo import archive_jobs as jobs
    root, target = tmp_path / "s", tmp_path / "t"
    registry, paths, census, proof = revision_fixture(root, ice=ice)
    month = "2024-05"
    path = paths[0] / "months" / month
    old = jobs._load(path / "catalogue.json")
    old["rejected"] = [{"scene_id": "bbox-only", "reason": "OPEN_RADIOMETRY_VERIFICATION_REQUIRED"}]
    jobs._atomic_json(path / "catalogue.json", old)
    old_result = jobs._load(path / "result.json")
    if not ice:
        old_result["summary"]["state"] = "PARTIAL_CATALOGUE"
        jobs._atomic_json(path / "result.json", old_result)
    # Remove stale whole-job pointers: this test exercises monthly outcomes.
    for name in ("result.json", "publication.json"):
        (paths[0] / name).unlink()
    result = module().prepare_revision(root, target, census, proof, registry=registry)
    copied = target / paths[0].name / "months" / month
    assert result["reused_months"] == 111
    assert result["metadata_corrections"] == [{"job_id": paths[0].name, "month": month}]
    assert jobs._load(copied / "result.json")["summary"]["state"] == ("ICE_LIMITED" if ice else "COMPLETE")
    assert jobs._load(copied / "catalogue.json")["scenes"] == old["scenes"]
    assert jobs._sha(next(copied.glob("*.tif"))) == jobs._sha(path / next(copied.glob("*.tif")).name)


@pytest.mark.parametrize("failure", ["running", "locked", "partial_registry", "corrupt_raster", "existing"])
def test_revision_refuses_unsafe_source_without_publishing(tmp_path, failure):
    from contextlib import nullcontext
    from backend.eo import archive_jobs as jobs
    root, target = tmp_path / "s", tmp_path / "t"
    registry, paths, census, proof = revision_fixture(root, process=failure == "corrupt_raster")
    if failure == "running": jobs._state(paths[0], "RUNNING")
    if failure == "partial_registry":
        manifest = jobs._load(proof / "manifest.json")
        manifest["state"] = "PARTIAL"
        jobs._atomic_json(proof / "manifest.json", manifest)
    if failure == "corrupt_raster": next(paths[0].rglob("*.tif")).write_bytes(b"damaged")
    if failure == "existing":
        target.mkdir()
        (target / "user.txt").write_text("preserve")
    with jobs.job_lock(paths[0]) if failure == "locked" else nullcontext():
        with pytest.raises((ValueError, FileExistsError)):
            module().prepare_revision(root, target, census, proof, registry=registry)
    if failure == "existing": assert (target / "user.txt").read_text() == "preserve"
    else: assert not target.exists()
