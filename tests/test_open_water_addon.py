"""Data-addon gates use real raster products, not minister-facing fixtures."""
import hashlib
import importlib
import json
from pathlib import Path
import zipfile

import pytest

from scripts.install_private_zips import extract_verified_archive, verify_sidecar

from backend.eo import archive_jobs as jobs
from backend.eo.test_archive_jobs import Archive, reader
from backend.eo.test_full_extent import plan_for_square


COMPONENTS = {"BALKHASH_LAKE": "balkhash-search-envelope-5km-v1",
              "ILI_KAZAKHSTAN_RIVER": "ili-kazakhstan-search-corridor-1.5km-v1",
              "ILI_DELTA": "ili-delta-ramsar-west-analytical-envelope-v1"}


def module():
    return importlib.import_module("scripts.open_water_addon")


def builder():
    return importlib.import_module("scripts.build_open_water_addon")


def test_data_zip_builder_refuses_to_overwrite_before_reading_source(tmp_path):
    output = tmp_path / "already.zip"
    output.write_bytes(b"existing user file")
    with pytest.raises(FileExistsError):
        builder().build(tmp_path / "missing", output)
    assert output.read_bytes() == b"existing user file"


def test_complete_data_zip_has_verified_bytes_and_no_repeated_images_or_model(tmp_path):
    source = tmp_path / "source"
    registry, _ = fixture(source, process=True)
    output = tmp_path / "delivery/water.zip"
    result = builder().build(source, output, registry=registry)
    assert result["bytes"] < 24_000_000_000
    verify_sidecar(output)
    extracted = tmp_path / "extracted"
    extract_verified_archive(output, extracted, "addon-manifest.json")
    assert (extracted / "archive/archive-manifest.json").is_file()
    audit = json.loads((extracted / "archive/numerical-audit.json").read_text())
    assert audit["checked_months"] == audit["expected_months"] == 111
    assert audit["scientific_validation"] == "COMPUTED_UNVALIDATED"
    assert (extracted / "install-open-water-addon.py").is_file()
    assert (extracted / "INSTALL_OPEN_WATER_ADDON_RU.md").is_file()
    assert (output.parent / "install-open-water-addon.py").is_file()
    assert (output.parent / "INSTALL_OPEN_WATER_ADDON_RU.md").is_file()
    with zipfile.ZipFile(output) as zipped:
        names = zipped.namelist()
    assert not any(name.endswith((".docker.tar", ".safetensors", ".env")) for name in names)
    with output.open("ab") as stream:
        stream.write(b"transfer corruption")
    with pytest.raises(ValueError, match="SHA256"):
        verify_sidecar(output)


def test_size_cap_failure_does_not_publish_partial_delivery(tmp_path, monkeypatch):
    registry, _ = fixture(tmp_path / "source", process=True)
    monkeypatch.setattr(builder(), "MAX_ZIP_BYTES", 1000)
    output = tmp_path / "delivery/water.zip"
    with pytest.raises(ValueError, match="24GB"):
        builder().build(tmp_path / "source", output, registry=registry)
    assert not output.exists()
    assert not output.with_name(output.name + ".sha256").exists()
    assert not (output.parent / "install-open-water-addon.py").exists()


def fixture(root, *, start="2023-10-21", end="2026-10-21", process=False):
    geometry = json.loads(json.dumps(plan_for_square(60)))
    checksum = hashlib.sha256(jobs._encoded(geometry)).hexdigest()
    registry = {"components": []}
    paths = []
    for scope, component in COMPONENTS.items():
        policy = {"target_association": "ALL_CLASSIFIED_WATER_WITHIN_AOI"}
        registry["components"].append({"component_id": component, "object_scope": scope,
            "geometry": geometry, "geometry_sha256": checksum, "analysis_policy": policy})
        path = jobs.create_job(root, geometry=geometry, start=start, end=end,
            provenance={"scope": scope, "source": "synthetic test only", "component_id": component,
                        "geometry_sha256": checksum, "analysis_policy": policy},
            resolution_m=30, tile_pixels=4)
        if process:
            jobs.run_job(path, archive=Archive(), reader=reader)
        paths.append(path)
    return registry, paths


def test_three_single_month_jobs_are_not_a_three_year_addon(tmp_path):
    source, target = tmp_path / "source", tmp_path / "target"
    registry, _ = fixture(source, start="2024-01-01", end="2024-01-31", process=True)
    with pytest.raises(ValueError, match="PERIOD"):
        module().prepare_archive(source, target, registry=registry)
    assert not target.exists()


@pytest.mark.parametrize("change,reason", [("geometry", "AOI"), ("method", "METHOD"), ("scope", "SCOPES"), ("association", "ASSOCIATION"), ("grid", "GRID"), ("months", "PERIOD")])
def test_wrong_archive_contract_is_rejected_before_copy(tmp_path, change, reason):
    source, target = tmp_path / "source", tmp_path / "target"
    registry, paths = fixture(source)
    plan = jobs._load(paths[1] / "plan.json")
    if change == "geometry":
        plan["grid"]["geometry"] = plan_for_square(90)
        plan["grid"]["geometry_sha256"] = hashlib.sha256(jobs._encoded(plan["grid"]["geometry"])).hexdigest()
    elif change == "method":
        plan["grid"]["method_version"] = "obsolete-method"
    elif change == "scope":
        plan["provenance"]["scope"] = "BALKHASH_LAKE"
    elif change == "association":
        plan["target_association"] = "CONNECTED_TO_REFERENCE_SEED"
    elif change == "grid":
        plan["grid"]["resolution_m"] = 100
    else:
        plan["months"] = ["2024-01"]
    jobs._atomic_json(paths[1] / "plan.json", plan)
    with pytest.raises(ValueError, match=reason):
        module().prepare_archive(source, target, registry=registry)
    assert not target.exists()


def test_existing_target_is_preserved_even_when_source_is_invalid(tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    (target / "user-data.txt").write_text("preserve")
    with pytest.raises(FileExistsError):
        module().prepare_archive(tmp_path / "missing", target)
    assert (target / "user-data.txt").read_text() == "preserve"


def test_source_root_symlink_is_not_resolved_before_link_rejection(tmp_path):
    source, target = tmp_path / "source", tmp_path / "target"
    registry, _ = fixture(source)
    link = tmp_path / "source-link"
    try:
        link.symlink_to(source, target_is_directory=True)
    except OSError:
        pytest.skip("Symlink creation requires host permission; covered on Linux")
    with pytest.raises(ValueError, match="LINK"):
        module().prepare_archive(link, target, registry=registry)
    assert not target.exists()


def test_wrong_reference_seed_cannot_change_which_lake_is_associated(tmp_path):
    source, target = tmp_path / "source", tmp_path / "target"
    registry, paths = fixture(source)
    component = registry["components"][0]
    component["analysis_policy"] = {"target_association": "CONNECTED_TO_REFERENCE_SEED", "reference_component_id": "lake-seed"}
    registry["components"].append({"component_id": "lake-seed", "geometry": component["geometry"],
                                    "geometry_sha256": component["geometry_sha256"]})
    plan = jobs._load(paths[0] / "plan.json")
    plan["target_association"] = "CONNECTED_TO_REFERENCE_SEED"
    plan["reference_seed"] = {"component_id": "lake-seed", "geometry": component["geometry"], "geometry_sha256": "0" * 64}
    jobs._atomic_json(paths[0] / "plan.json", plan)
    with pytest.raises(ValueError, match="ASSOCIATION_REFERENCE"):
        module().prepare_archive(source, target, registry=registry)
    assert not target.exists()


def test_actual_111_month_copy_has_numeric_audit_and_hashes_without_validation_promotion(tmp_path):
    source, target = tmp_path / "source", tmp_path / "verified"
    registry, _ = fixture(source, process=True)
    report = module().prepare_archive(source, target, registry=registry)
    assert report["expected_months"] == 111
    assert report["numeric_audit"]["checked_months"] == 111
    assert report["scientific_validation"] == "COMPUTED_UNVALIDATED"
    manifest = json.loads((target / "archive-manifest.json").read_text())
    assert manifest["period"] == {"start": "2023-10-21", "end": "2026-10-21"}
    assert set(manifest["scopes"]) == set(COMPONENTS)
    for name, entry in manifest["files"].items():
        data = (target / name).read_bytes()
        assert len(data) == entry["bytes"]
        assert hashlib.sha256(data).hexdigest() == entry["sha256"]
    audit = json.loads((target / "numerical-audit.json").read_text())
    assert audit["temporal_state"] == "COMPLETE"
    assert audit["checked_months"] == 111
