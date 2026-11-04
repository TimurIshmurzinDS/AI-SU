import hashlib
import json
from pathlib import Path
import subprocess
import sys

from backend.eo import archive_jobs as jobs
from backend.eo.test_archive_jobs import Archive, reader
from backend.eo.test_full_extent import plan_for_square
from backend.eo.test_source_radiometry import ambiguous_item, evidence


def fixture(tmp_path):
    raw = ambiguous_item()
    raw["geometry"] = json.loads(json.dumps(plan_for_square(120)))
    checked = evidence(tmp_path, raw)
    root, registry = tmp_path / "archive", tmp_path / "registry"
    job = jobs.create_job(root, geometry=raw["geometry"], start="2024-07-01", end="2024-07-31",
                          provenance={"scope": "BALKHASH_LAKE", "source": "synthetic raster fixture"},
                          resolution_m=30, tile_pixels=2)
    catalogue = job / "months/2024-07/catalogue.json"
    jobs._atomic_json(catalogue, {"state": "COMPLETE", "scenes": [],
                                 "rejected": [{"scene_id": raw["id"], "reason": "OPEN_RADIOMETRY_VERIFICATION_REQUIRED"}]})
    record = registry / "records" / (checked["metadata_sha256"] + ".json")
    jobs._atomic_json(record, checked)
    jobs._atomic_json(registry / "inventory.json", {"scenes": [{"raw_metadata": raw}]})
    jobs._atomic_json(registry / "manifest.json", {
        "expected_scenes": 1, "verified_scenes": 1, "pending_scenes": 0,
        "inventory_sha256": jobs._sha(registry / "inventory.json"),
        "records": [{"metadata_sha256": checked["metadata_sha256"],
                     "relative_path": "records/" + record.name, "sha256": jobs._sha(record)}], "failures": []})
    return root, registry, job, catalogue


def invoke(root, registry, apply=False, job_ids=None):
    command = [sys.executable, "-m", "scripts.recover_open_water_radiometry", "--archive-root", str(root),
               "--registry-root", str(registry)]
    if apply:
        command.append("--apply")
    for job_id in job_ids or []:
        command += ["--job-id", job_id]
    return subprocess.run(command, cwd=Path(__file__).resolve().parents[1], text=True, capture_output=True)


def test_recovery_plan_is_read_only(tmp_path):
    root, registry, job, catalogue = fixture(tmp_path)
    before = catalogue.read_bytes()
    result = invoke(root, registry)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["restored_scenes"] == 1
    assert catalogue.read_bytes() == before
    assert not (job / "radiometry-recovery-history").exists()


def test_recovery_restores_bound_evidence_and_preserves_original_catalogue(tmp_path):
    root, registry, job, catalogue = fixture(tmp_path)
    checksum = hashlib.sha256(catalogue.read_bytes()).hexdigest()
    result = invoke(root, registry, apply=True)
    assert result.returncode == 0, result.stderr
    current = jobs._load(catalogue)
    assert current["rejected"] == []
    assert current["scenes"][0]["bands"]["green"]["offset"] == 0
    assert (job / "radiometry-recovery-history" / (checksum + ".json")).is_file()
    completed = jobs.run_job(job, archive=Archive(), reader=reader)
    assert completed["state"] == "COMPLETE"


def test_recovery_does_not_reuse_pixels_computed_from_different_source_set(tmp_path):
    root, registry, job, catalogue = fixture(tmp_path)
    jobs.run_job(job, archive=Archive(), reader=reader)
    before = catalogue.read_bytes()
    result = invoke(root, registry, apply=True)
    assert result.returncode == 2, result.stderr
    assert "NEW_JOB_REVISION" in result.stdout
    assert catalogue.read_bytes() == before


def test_recovery_cannot_mutate_catalogues_while_worker_holds_job_lock(tmp_path):
    root, registry, job, catalogue = fixture(tmp_path)
    before = catalogue.read_bytes()
    with jobs.job_lock(job):
        result = invoke(root, registry, apply=True)
    assert result.returncode == 2, result.stderr
    assert "ALREADY_RUNNING" in result.stdout
    assert catalogue.read_bytes() == before


def test_stopped_job_can_recover_without_locking_or_mutating_other_active_job(tmp_path):
    root, registry, first, catalogue = fixture(tmp_path)
    second = jobs.create_job(root, geometry=plan_for_square(120), start="2024-07-01", end="2024-07-31",
                             provenance={"scope": "ILI_DELTA", "source": "synthetic raster fixture"},
                             resolution_m=30, tile_pixels=2)
    second_catalogue = second / "months/2024-07/catalogue.json"
    jobs._atomic_json(second_catalogue, jobs._load(catalogue))
    before = catalogue.read_bytes()
    with jobs.job_lock(first):
        result = invoke(root, registry, apply=True, job_ids=[second.name])
    assert result.returncode == 0, result.stderr
    assert catalogue.read_bytes() == before
    assert jobs._load(second_catalogue)["rejected"] == []
    assert len(jobs._load(second_catalogue)["scenes"]) == 1
    assert json.loads(result.stdout)["selected_jobs"] == [second.name]


def test_unknown_job_selection_cannot_silently_recover_every_job(tmp_path):
    root, registry, job, catalogue = fixture(tmp_path)
    before = catalogue.read_bytes()
    result = invoke(root, registry, apply=True, job_ids=["../outside"])
    assert result.returncode == 2
    assert "JOB_SELECTION" in result.stdout
    assert catalogue.read_bytes() == before
