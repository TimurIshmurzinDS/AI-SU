#!/usr/bin/env python3
"""Install a verified data-only addon without changing application settings.

The installed container is stopped/restarted, not recreated from a guessed
Compose configuration. Its exact image, ports, environment and integrations
therefore remain unchanged. Existing archive directories are renamed, never
deleted. Scientific checks run offline in that same installed image.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import time
import uuid
import zipfile


MOUNT = "/var/lib/ai-su/parser/eo/full_extent"
MAX_ZIP_BYTES = 24_000_000_000
METHOD = "open-s2-ndwi-fixed-grid-v2-radiometry"
SCOPES = ["BALKHASH_LAKE", "ILI_DELTA", "ILI_KAZAKHSTAN_RIVER"]


def _docker(args: list[str]) -> str:
    result = subprocess.run(["docker", *args], text=True, capture_output=True, check=False)
    if result.returncode:
        # Inspect/config output can include credentials. Never echo it on failure.
        raise RuntimeError(f"ADDON_DOCKER_COMMAND_FAILED:{args[0]}:exit={result.returncode}")
    return result.stdout


def _load_helper(path: Path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("ADDON_INSTALLED_TRANSPORT_HELPER_MISSING")
    spec = importlib.util.spec_from_file_location("ai_su_installed_transport", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _inspect_application(project: Path) -> dict:
    ids = _docker(["ps", "--filter", "label=com.docker.compose.service=app", "--format", "{{.ID}}"])
    candidates = []
    for identifier in ids.split():
        info = json.loads(_docker(["inspect", identifier]))[0]
        labels = info.get("Config", {}).get("Labels") or {}
        working = Path(labels.get("com.docker.compose.project.working_dir", ""))
        if (working.resolve() not in {project, project / "runtime/AI-For-Energy"}
                or labels.get("com.docker.compose.service") != "app"
                or not labels.get("com.docker.compose.project")):
            continue
        candidates.append(info)
    if len(candidates) != 1:
        raise ValueError("ADDON_EXACTLY_ONE_RUNNING_PROJECT_APP_REQUIRED")
    info = candidates[0]
    mounts = [m for m in info.get("Mounts", []) if m.get("Destination") == MOUNT]
    if len(mounts) != 1 or mounts[0].get("Type") != "bind" or mounts[0].get("RW") is not False:
        raise ValueError("ADDON_READ_ONLY_ARCHIVE_BIND_REQUIRED")
    source = Path(mounts[0]["Source"])
    allowed = {project / "AI-Su-open-water-archive",
               project / "runtime/AI-For-Energy/release/empty-open-water-archive"}
    if (source not in allowed or source.resolve() != source or source.is_symlink()
            or not source.is_dir()):
        raise ValueError("ADDON_UNEXPECTED_ARCHIVE_SOURCE")
    info["archive_source"] = str(source)
    return info


def _journal(path: Path, data: dict) -> None:
    temporary = path.with_suffix(".partial")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


@contextmanager
def _project_lock(project: Path):
    path = project / ".open-water-addon.lock"
    try:
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise RuntimeError("ADDON_INSTALLATION_LOCKED: inspect interrupted installation before removing lock") from None
    try:
        os.write(descriptor, str(os.getpid()).encode("ascii"))
        yield
    finally:
        os.close(descriptor)
        path.unlink()


def _semantic_check(staged: Path, image: str) -> dict:
    if "," in str(staged):
        raise ValueError("ADDON_COMMA_IN_MOUNT_PATH_UNSUPPORTED")
    code = (
        "import importlib.util,json; from pathlib import Path; "
        "from scripts.audit_open_water_products import audit_archive; "
        "s=importlib.util.spec_from_file_location('addon_verifier','/addon/verifier.py'); "
        "v=importlib.util.module_from_spec(s); s.loader.exec_module(v); "
        "v.archive_contract(Path('/addon/archive')); "
        "a=audit_archive(Path('/addon/archive')); "
        "assert a['verification_state']=='PASS' and a['temporal_state']=='COMPLETE' "
        "and a['expected_months']==111 and a['checked_months']==111, 'ADDON_NUMERICAL_AUDIT_FAILED'; "
        "print(json.dumps({k:a[k] for k in ('verification_state','temporal_state','expected_months',"
        "'checked_months','scientific_validation')}))"
    )
    output = _docker(["run", "--rm", "--network", "none", "--read-only", "--tmpfs", "/tmp:rw,noexec,nosuid,size=256m",
        "--mount", f"type=bind,src={staged},dst=/addon,readonly", "--entrypoint", "python", image, "-c", code])
    audit = json.loads(output)
    if (audit.get("verification_state") != "PASS" or audit.get("temporal_state") != "COMPLETE"
            or audit.get("expected_months") != 111 or audit.get("checked_months") != 111
            or audit.get("scientific_validation") != "COMPUTED_UNVALIDATED"):
        raise ValueError("ADDON_SEMANTIC_AUDIT_INCOMPLETE")
    return audit


def _wait_ready(identifier: str) -> None:
    deadline = time.monotonic() + 120
    while True:
        state = json.loads(_docker(["inspect", identifier]))[0]["State"]
        if state.get("Running") and state.get("Health", {}).get("Status") == "healthy":
            return
        if not state.get("Running") or time.monotonic() >= deadline:
            raise RuntimeError("ADDON_APP_NOT_HEALTHY")
        time.sleep(2)


def _verify_active_manifest(identifier: str, source: Path) -> None:
    manifest = source / "archive-manifest.json"
    if manifest.is_file():
        expected = hashlib.sha256(manifest.read_bytes()).hexdigest()
        assertion = f"hashlib.sha256(p.read_bytes()).hexdigest() == '{expected}'"
    else:
        assertion = "not p.exists()"
    code = ("import hashlib; from pathlib import Path; "
            f"p=Path('{MOUNT}/archive-manifest.json'); assert {assertion}; print('OK')")
    if _docker(["exec", identifier, "python", "-c", code]).strip() != "OK":
        raise RuntimeError("ADDON_ACTIVE_MOUNT_NOT_VERIFIED")


def _activate(record: dict, journal: Path) -> dict:
    source, staged, backup = (Path(record[key]) for key in ("active_archive", "staged_archive", "backup"))
    identifier = record["application_id"]
    if os.stat(staged.parent).st_dev != os.stat(source.parent).st_dev:
        raise ValueError("ADDON_ATOMIC_RENAME_REQUIRES_SAME_FILESYSTEM")
    _docker(["stop", identifier])
    moved_old = moved_new = False
    try:
        source.rename(backup)
        moved_old = True
        record["state"] = "PREVIOUS_ARCHIVE_SAVED"
        _journal(journal, record)
        staged.rename(source)
        moved_new = True
        record["state"] = "RESTARTING"
        _journal(journal, record)
        _docker(["start", identifier])
        _wait_ready(identifier)
        # Reading inside the restarted container proves the mount was refreshed.
        _verify_active_manifest(identifier, source)
        record["state"] = "ACTIVE"
        _journal(journal, record)
        return record
    except BaseException as failure:
        try:
            _docker(["stop", identifier])
            if moved_new:
                source.rename(journal.parent / "failed-archive")
            if moved_old:
                backup.rename(source)
            _docker(["start", identifier])
            _wait_ready(identifier)
            _verify_active_manifest(identifier, source)
            record["state"] = "ROLLED_BACK"
            _journal(journal, record)
        except BaseException:
            record["state"] = "MANUAL_RECOVERY_REQUIRED"
            _journal(journal, record)
            raise RuntimeError(f"ADDON_MANUAL_RECOVERY_REQUIRED:{journal}") from failure
        raise RuntimeError(f"ADDON_ROLLED_BACK:{journal}") from failure


def install_addon(archive: Path, project: Path, *, prepare_only: bool = False) -> dict:
    project, archive = Path(project), Path(archive)
    if project.is_symlink() or not project.is_dir() or archive.is_symlink() or not archive.is_file():
        raise ValueError("ADDON_PROJECT_OR_ARCHIVE_INVALID")
    project, archive = project.resolve(), archive.resolve()
    if archive.stat().st_size > MAX_ZIP_BYTES:
        raise ValueError("ADDON_ZIP_EXCEEDS_24GB")
    helper = _load_helper(project / "install-ai-su.py")
    with _project_lock(project):
        helper.verify_sidecar(archive)
        with zipfile.ZipFile(archive) as zipped:
            manifests = [info for info in zipped.infolist() if info.filename.endswith("/addon-manifest.json")]
            if len(manifests) != 1 or manifests[0].file_size > 16_000_000:
                raise ValueError("ADDON_MANIFEST_INVALID")
            manifest = json.loads(zipped.read(manifests[0]))
        if (manifest.get("schema") != "ai-su-open-water-addon/v1"
                or manifest.get("period") != {"start": "2023-10-21", "end": "2026-10-21"}
                or manifest.get("expected_months") != 111 or manifest.get("method_version") != METHOD
                or manifest.get("scopes") != SCOPES):
            raise ValueError("ADDON_PERIOD_SCOPES_OR_METHOD_INVALID")
        app = _inspect_application(project)
        parent = project / ".open-water-addons"
        if parent.is_symlink():
            raise ValueError("ADDON_STAGING_LINK_INVALID")
        stage = parent / uuid.uuid4().hex
        stage.mkdir(parents=True, mode=0o700)
        helper.extract_verified_archive(archive, stage, "addon-manifest.json")
        if not (stage / "archive/archive-manifest.json").is_file() or not (stage / "verifier.py").is_file():
            raise ValueError("ADDON_ARCHIVE_OR_VERIFIER_MISSING")
        # Transport uses secure 0600 temporary files. These public scientific
        # assets must also be readable by the installed non-root app user.
        # Change only this newly created, verified staging tree, never old data.
        stage.chmod(0o755)
        for path in stage.rglob("*"):
            path.chmod(0o755 if path.is_dir() else 0o644)
        audit = _semantic_check(stage, app["Image"])
        source = Path(app["archive_source"])
        record = {"state": "PREPARED", "application_id": app["Id"], "application_image": app["Image"],
            "active_archive": str(source), "staged_archive": str(stage / "archive"),
            "backup": str(source.with_name(source.name + ".backup-" + stage.name)),
            "scientific_validation": audit["scientific_validation"], "audit": audit,
            "archive_zip_sha256": archive.with_name(archive.name + ".sha256").read_text(encoding="ascii").split()[0],
            "active_manifest_sha256": hashlib.sha256((stage / "archive/archive-manifest.json").read_bytes()).hexdigest()}
        journal = stage / "installation.json"
        record["journal"] = str(journal)
        _journal(journal, record)
        if prepare_only:
            return record
        return _activate(record, journal)


def rollback_addon(journal: Path, project: Path) -> dict:
    project, journal = Path(project), Path(journal)
    if project.is_symlink() or journal.is_symlink() or not journal.is_file():
        raise ValueError("ADDON_ROLLBACK_PATH_INVALID")
    project = project.resolve()
    if (journal.resolve() != journal.absolute() or journal.name != "installation.json"
            or journal.parent.parent != project / ".open-water-addons"):
        raise ValueError("ADDON_ROLLBACK_JOURNAL_OUTSIDE_PROJECT")
    with _project_lock(project):
        record = json.loads(journal.read_text(encoding="utf-8"))
        if record.get("state") != "ACTIVE":
            raise ValueError("ADDON_ROLLBACK_REQUIRES_ACTIVE_INSTALLATION")
        app = _inspect_application(project)
        source = Path(app["archive_source"])
        backup = source.with_name(source.name + ".backup-" + journal.parent.name)
        if (record.get("application_id") != app["Id"] or record.get("application_image") != app["Image"]
                or record.get("active_archive") != str(source) or record.get("backup") != str(backup)
                or backup.is_symlink() or not backup.is_dir() or backup.resolve() != backup):
            raise ValueError("ADDON_ROLLBACK_APP_OR_BACKUP_CHANGED")
        active_manifest = source / "archive-manifest.json"
        if (not active_manifest.is_file()
                or hashlib.sha256(active_manifest.read_bytes()).hexdigest() != record.get("active_manifest_sha256")):
            raise ValueError("ADDON_ACTIVE_ARCHIVE_CHANGED")
        withdrawn = journal.parent / "withdrawn-archive"
        if withdrawn.exists() or withdrawn.is_symlink():
            raise FileExistsError("ADDON_WITHDRAWN_ARCHIVE_ALREADY_EXISTS")
        identifier = app["Id"]
        _docker(["stop", identifier])
        moved_new = moved_old = False
        try:
            source.rename(withdrawn)
            moved_new = True
            backup.rename(source)
            moved_old = True
            record["state"] = "RESTORING_PREVIOUS_ARCHIVE"
            _journal(journal, record)
            _docker(["start", identifier])
            _wait_ready(identifier)
            _verify_active_manifest(identifier, source)
            record.update(state="ROLLED_BACK", withdrawn_archive=str(withdrawn))
            _journal(journal, record)
            return record
        except BaseException as failure:
            try:
                _docker(["stop", identifier])
                if moved_old:
                    source.rename(backup)
                if moved_new:
                    withdrawn.rename(source)
                _docker(["start", identifier])
                _wait_ready(identifier)
                _verify_active_manifest(identifier, source)
                record.update(state="ACTIVE", rollback_attempt_failed=True)
                _journal(journal, record)
            except BaseException:
                record["state"] = "MANUAL_RECOVERY_REQUIRED"
                _journal(journal, record)
                raise RuntimeError(f"ADDON_MANUAL_RECOVERY_REQUIRED:{journal}") from failure
            raise RuntimeError(f"ADDON_ROLLBACK_FAILED_NEW_ARCHIVE_RESTORED:{journal}") from failure


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, nargs="?")
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--rollback", type=Path, metavar="INSTALLATION_JSON")
    args = parser.parse_args()
    if args.rollback is not None:
        if args.archive is not None or args.prepare_only:
            parser.error("--rollback cannot be combined with an archive or --prepare-only")
        result = rollback_addon(args.rollback.absolute(), args.project)
    else:
        if args.archive is None:
            parser.error("provide the addon ZIP or --rollback INSTALLATION_JSON")
        result = install_addon(args.archive, args.project, prepare_only=args.prepare_only)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
