"""Real ZIP/filesystem tests; Docker is the only external boundary doubled here."""
import hashlib
import importlib
import json
import os
import shutil
import stat
import zipfile
from pathlib import Path

import pytest


def module():
    return importlib.import_module("scripts.install_open_water_addon")


def package(tmp_path, *, change=None):
    project = tmp_path / "project"
    project.mkdir()
    shutil.copyfile(Path("scripts/install_private_zips.py"), project / "install-ai-su.py")
    mount = project / "runtime/AI-For-Energy/release/empty-open-water-archive"
    mount.mkdir(parents=True)
    (mount / "previous.txt").write_text("previous archive")
    (project / ".env").write_text("SESSION_COOKIE_SECURE=true\nFRONTEND_URL=https://water.example\n")
    files = {"archive/data.txt": b"new verified archive", "archive/archive-manifest.json": b'{"fixture":true}\n',
             "verifier.py": b"# Docker-only semantic verifier fixture\n"}
    manifest = {"schema": "ai-su-open-water-addon/v1",
        "period": {"start": "2023-10-21", "end": "2026-10-21"}, "expected_months": 111,
        "method_version": "open-s2-ndwi-fixed-grid-v2-radiometry",
        "scopes": ["BALKHASH_LAKE", "ILI_DELTA", "ILI_KAZAKHSTAN_RIVER"],
        "files": {name: {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                  for name, data in files.items()}}
    if change == "period":
        manifest["period"]["start"] = "2026-10-01"
    if change == "traversal":
        files["../outside.txt"] = b"bad"
        manifest["files"]["../outside.txt"] = {"bytes": 3, "sha256": hashlib.sha256(b"bad").hexdigest()}
    archive = tmp_path / "addon.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zipped:
        for name, data in files.items():
            zipped.writestr("addon/" + name, b"CORRUPT" if change == "file-hash" and name == "archive/data.txt" else data)
        zipped.writestr("addon/addon-manifest.json", json.dumps(manifest))
    sidecar = archive.with_name(archive.name + ".sha256")
    sidecar.write_text(hashlib.sha256(archive.read_bytes()).hexdigest() + "  " + archive.name + "\n", encoding="ascii")
    if change == "zip-hash":
        sidecar.write_text("0" * 64 + "  " + archive.name + "\n", encoding="ascii")
    return project, mount, archive


class Docker:
    def __init__(self, project, mount, *, semantic_failure=False, start_failure=False, rw=False):
        self.project, self.mount = project, mount
        self.semantic_failure, self.start_failure, self.rw = semantic_failure, start_failure, rw
        self.calls, self.starts = [], 0

    def __call__(self, args):
        self.calls.append(args)
        if args[0] == "ps":
            return "actual-app\n"
        if args[0] == "inspect":
            return json.dumps([{"Id": "actual-app", "Image": "sha256:actual-running-image",
                "Config": {"Labels": {"com.docker.compose.service": "app", "com.docker.compose.project": "actual-public-project",
                    "com.docker.compose.project.working_dir": str(self.project / "runtime/AI-For-Energy")},
                    "Env": ["SESSION_COOKIE_SECURE=true", "FRONTEND_URL=https://water.example"]},
                "Mounts": [{"Type": "bind", "Source": str(self.mount),
                    "Destination": "/var/lib/ai-su/parser/eo/full_extent", "RW": self.rw}],
                "State": {"Running": True, "Health": {"Status": "healthy"}}}])
        if args[0] == "run":
            assert "--network" in args and args[args.index("--network") + 1] == "none"
            assert "sha256:actual-running-image" in args
            assert not any(part.startswith("SESSION_COOKIE") for part in args)
            if self.semantic_failure:
                raise RuntimeError("semantic validation failed")
            return json.dumps({"verification_state": "PASS", "temporal_state": "COMPLETE",
                               "expected_months": 111, "checked_months": 111,
                               "scientific_validation": "COMPUTED_UNVALIDATED"})
        if args[0] == "start":
            self.starts += 1
            if self.start_failure and self.starts == 1:
                raise RuntimeError("app restart failed")
        elif args[0] == "exec":
            if (self.mount / "data.txt").exists():
                assert (self.mount / "data.txt").read_bytes() == b"new verified archive"
            else:
                assert (self.mount / "previous.txt").read_text() == "previous archive"
            return "OK\n"
        elif args[0] != "stop":
            raise AssertionError(f"unexpected Docker command: {args[0]}")
        return "actual-app\n"


@pytest.mark.parametrize("change", ["zip-hash", "file-hash", "traversal", "period"])
def test_bad_archive_cannot_touch_active_data(tmp_path, monkeypatch, change):
    project, mount, archive = package(tmp_path, change=change)
    docker = Docker(project, mount)
    monkeypatch.setattr(module(), "_docker", docker)
    with pytest.raises((ValueError, OSError)):
        module().install_addon(archive, project)
    assert (mount / "previous.txt").read_text() == "previous archive"
    assert not any(call[0] in {"stop", "start"} for call in docker.calls)
    assert not (tmp_path / "outside.txt").exists()


def test_prepare_only_runs_semantic_check_on_staged_copy_without_stopping_app(tmp_path, monkeypatch):
    project, mount, archive = package(tmp_path)
    docker = Docker(project, mount)
    monkeypatch.setattr(module(), "_docker", docker)
    result = module().install_addon(archive, project, prepare_only=True)
    assert result["state"] == "PREPARED"
    assert (Path(result["staged_archive"]) / "data.txt").read_bytes() == b"new verified archive"
    assert (mount / "previous.txt").is_file()
    assert any(call[0] == "run" for call in docker.calls)
    assert not any(call[0] in {"stop", "start"} for call in docker.calls)


def test_semantically_invalid_data_never_replaces_active_archive(tmp_path, monkeypatch):
    project, mount, archive = package(tmp_path)
    docker = Docker(project, mount, semantic_failure=True)
    monkeypatch.setattr(module(), "_docker", docker)
    with pytest.raises(RuntimeError, match="semantic"):
        module().install_addon(archive, project)
    assert (mount / "previous.txt").is_file()
    assert not any(call[0] == "stop" for call in docker.calls)


def test_activation_preserves_public_configuration_and_restarts_only_exact_app(tmp_path, monkeypatch):
    project, mount, archive = package(tmp_path)
    previous_env = (project / ".env").read_bytes()
    docker = Docker(project, mount)
    monkeypatch.setattr(module(), "_docker", docker)
    result = module().install_addon(archive, project)
    assert result["state"] == "ACTIVE"
    assert (mount / "data.txt").is_file()
    assert (Path(result["backup"]) / "previous.txt").read_text() == "previous archive"
    assert (project / ".env").read_bytes() == previous_env
    mutations = [call for call in docker.calls if call[0] in {"stop", "start"}]
    assert mutations == [["stop", "actual-app"], ["start", "actual-app"]]
    assert result["scientific_validation"] == "COMPUTED_UNVALIDATED"


def test_failed_restart_restores_original_and_retains_failed_new_data(tmp_path, monkeypatch):
    project, mount, archive = package(tmp_path)
    docker = Docker(project, mount, start_failure=True)
    monkeypatch.setattr(module(), "_docker", docker)
    with pytest.raises(RuntimeError, match="ROLLED_BACK"):
        module().install_addon(archive, project)
    assert (mount / "previous.txt").is_file()
    assert len(list((project / ".open-water-addons").glob("*/failed-archive/data.txt"))) == 1
    assert docker.starts == 2


def test_writable_archive_mount_is_refused_before_stop(tmp_path, monkeypatch):
    project, mount, archive = package(tmp_path)
    docker = Docker(project, mount, rw=True)
    monkeypatch.setattr(module(), "_docker", docker)
    with pytest.raises(ValueError, match="READ_ONLY"):
        module().install_addon(archive, project)
    assert (mount / "previous.txt").is_file()
    assert not any(call[0] == "stop" for call in docker.calls)


@pytest.mark.skipif(os.name != "posix", reason="POSIX permissions acceptance runs on Linux")
def test_staged_data_is_readable_by_non_root_container_user(tmp_path, monkeypatch):
    project, mount, archive = package(tmp_path)
    docker = Docker(project, mount)
    monkeypatch.setattr(module(), "_docker", docker)
    result = module().install_addon(archive, project, prepare_only=True)
    staged = Path(result["staged_archive"])
    assert staged.parent.stat().st_mode & stat.S_IXOTH
    assert staged.stat().st_mode & stat.S_IXOTH
    assert (staged / "data.txt").stat().st_mode & stat.S_IROTH


def test_explicit_rollback_restores_previous_archive_without_changing_public_settings(tmp_path, monkeypatch):
    project, mount, archive = package(tmp_path)
    docker = Docker(project, mount)
    monkeypatch.setattr(module(), "_docker", docker)
    result = module().install_addon(archive, project)
    restored = module().rollback_addon(Path(result["journal"]), project)
    assert restored["state"] == "ROLLED_BACK"
    assert (mount / "previous.txt").read_text() == "previous archive"
    assert (Path(restored["withdrawn_archive"]) / "data.txt").is_file()
    assert (project / ".env").read_text() == "SESSION_COOKIE_SECURE=true\nFRONTEND_URL=https://water.example\n"
    assert docker.starts == 2


def test_rollback_refuses_when_active_data_changed_after_installation(tmp_path, monkeypatch):
    project, mount, archive = package(tmp_path)
    docker = Docker(project, mount)
    monkeypatch.setattr(module(), "_docker", docker)
    result = module().install_addon(archive, project)
    (mount / "archive-manifest.json").write_text("changed after install")
    docker.calls.clear()
    with pytest.raises(ValueError, match="ACTIVE_ARCHIVE_CHANGED"):
        module().rollback_addon(Path(result["journal"]), project)
    assert not any(call[0] == "stop" for call in docker.calls)
    assert (mount / "data.txt").is_file()


def test_existing_install_lock_prevents_concurrent_activation(tmp_path, monkeypatch):
    project, mount, archive = package(tmp_path)
    (project / ".open-water-addon.lock").write_text("another installer")
    docker = Docker(project, mount)
    monkeypatch.setattr(module(), "_docker", docker)
    with pytest.raises(RuntimeError, match="LOCKED"):
        module().install_addon(archive, project)
    assert (mount / "previous.txt").is_file()
    assert (project / ".open-water-addon.lock").read_text() == "another installer"
    assert not docker.calls
