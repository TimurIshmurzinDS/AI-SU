import json
from pathlib import Path
import subprocess
import sys

from backend.eo import archive_jobs as jobs
from backend.eo.test_source_radiometry import ambiguous_item, evidence


def invoke(tmp_path, *, cached=True, tampered=False):
    raw = ambiguous_item()
    checked = evidence(tmp_path, raw)
    inventory = tmp_path / "inventory.json"
    inventory.write_text(json.dumps({"scenes": [{"raw_metadata": raw}]}))
    output = tmp_path / "registry"
    if cached:
        record = output / "records" / (checked["metadata_sha256"] + ".json")
        jobs._atomic_json(record, checked)
        if tampered:
            document = json.loads(record.read_text())
            document["bands"]["green"]["difference_dn"] = 0
            record.write_text(json.dumps(document))
    completed = subprocess.run([
        sys.executable, "-m", "scripts.verify_open_water_radiometry", "--inventory", str(inventory),
        "--output-root", str(output), "--workers", "1", "--offline",
    ], cwd=Path(__file__).resolve().parents[1], text=True, capture_output=True)
    return completed, output


def test_offline_registry_checks_all_bound_records_without_network(tmp_path):
    completed, output = invoke(tmp_path)
    assert completed.returncode == 0, completed.stderr
    manifest = jobs._load(output / "manifest.json")
    assert manifest["expected_scenes"] == 1
    assert manifest["verified_scenes"] == 1
    assert manifest["failures"] == []
    assert (output / "inventory.json").is_file()


def test_missing_source_check_is_not_a_successful_offline_verification(tmp_path):
    completed, output = invoke(tmp_path, cached=False)
    assert completed.returncode == 2, completed.stderr
    manifest = jobs._load(output / "manifest.json")
    assert manifest["verified_scenes"] == 0
    assert len(manifest["failures"]) == 1


def test_tampered_source_evidence_is_not_reused_or_rewritten(tmp_path):
    completed, output = invoke(tmp_path, tampered=True)
    assert completed.returncode == 2, completed.stderr
    manifest = jobs._load(output / "manifest.json")
    assert manifest["verified_scenes"] == 0
    assert len(manifest["failures"]) == 1
