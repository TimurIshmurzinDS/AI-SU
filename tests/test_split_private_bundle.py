import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

from scripts import split_private_bundle


def test_partition_keeps_all_local_model_assets_out_of_project():
    core, model = split_private_bundle.partition_files({
        ".env": {}, "ai-su-app.docker.tar": {}, "ai-su-local.docker.tar": {},
        "AI-Su-model-8b-v0.3.0/base/model-00001.safetensors": {},
        "AI-Su-model-8b-v0.3.0/adapter_config.json": {},
        "AI-Su-dataset/data.json": {},
    })
    assert set(core) == {".env", "ai-su-app.docker.tar", "AI-Su-dataset/data.json"}
    assert set(model) == {
        "ai-su-local.docker.tar", "AI-Su-model-8b-v0.3.0/base/model-00001.safetensors",
        "AI-Su-model-8b-v0.3.0/adapter_config.json",
    }


def test_model_manifest_verification_detects_corrupted_weights(tmp_path):
    weights = tmp_path / "weights.bin"
    weights.write_bytes(b"weights")
    (tmp_path / "model-manifest.json").write_text(json.dumps({"files": {
        "weights.bin": {"bytes": 7, "sha256": hashlib.sha256(b"weights").hexdigest()},
    }}))
    verifier = Path(__file__).resolve().parents[1] / "scripts/verify_private_bundle.py"
    command = [sys.executable, str(verifier), str(tmp_path), "--manifest", "model-manifest.json"]
    good = subprocess.run(command, capture_output=True, text=True)
    assert good.returncode == 0, good.stderr
    assert json.loads(good.stdout)["status"] == "PASS"
    weights.write_bytes(b"changed")
    bad = subprocess.run(command, capture_output=True, text=True)
    assert bad.returncode == 1
    assert json.loads(bad.stdout)["failures"] == ["SHA256:weights.bin"]


def test_split_bundle_ships_standalone_one_command_installer(tmp_path):
    bundle = tmp_path / "ai-su-private-test"
    bundle.mkdir()
    payload = {
        "start.sh": b"#!/bin/sh\n",
        "deploy-linux.sh": b"#!/bin/sh\n",
        "ai-su-local.docker.tar": b"local image",
        "AI-Su-model-8b-v0.3.0/base/config.json": b"{}",
        "AI-Su-model-8b-v0.3.0/adapter_model.safetensors": b"weights",
    }
    entries = {}
    for relative, data in payload.items():
        target = bundle / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        entries[relative] = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    (bundle / "bundle-manifest.json").write_text(json.dumps({"files": entries}), encoding="utf-8")
    with zipfile.ZipFile(bundle / "AI-For-Energy-source.zip", "w") as source:
        source.writestr("AI-For-Energy/README.md", "source")

    output = tmp_path / "release"
    archives = split_private_bundle.build(bundle, output)

    assert (output / "install-ai-su.py").is_file()
    with zipfile.ZipFile(archives[0]) as project_zip:
        names = project_zip.namelist()
        assert any(name.endswith("/install-ai-su.py") for name in names)
        manifest_name = next(name for name in names if name.endswith("/bundle-manifest.json"))
        manifest = json.loads(project_zip.read(manifest_name))
        assert "install-ai-su.py" in manifest["files"]
