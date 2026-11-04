"""Build a data-only USB addon after the strict 111-outcome archive gate."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import tempfile
import zipfile

from scripts.open_water_addon import prepare_archive
from scripts.build_private_container_bundle import sha256


ROOT = Path(__file__).resolve().parents[1]
MAX_ZIP_BYTES = 24_000_000_000
INSTALLER_NAME = "install-open-water-addon.py"
GUIDE_NAME = "INSTALL_OPEN_WATER_ADDON_RU.md"


def build(source: Path, output: Path, *, registry: dict | None = None) -> dict:
    output = Path(output)
    sidecar = output.with_name(output.name + ".sha256")
    public = [output, sidecar, output.parent / INSTALLER_NAME, output.parent / GUIDE_NAME]
    for path in public:
        if path.exists() or path.is_symlink():
            raise FileExistsError(f"Refusing to overwrite addon delivery file: {path}")
    output.parent.mkdir(parents=True, exist_ok=True)
    created = []
    try:
        with tempfile.TemporaryDirectory(prefix=".ow-", dir=output.parent) as temporary:
            stage = Path(temporary)
            payload = stage / "payload"
            payload.mkdir()
            prepared = prepare_archive(source, payload / "archive", registry=registry)
            extras = {
                "verifier.py": ROOT / "scripts/open_water_addon.py",
                INSTALLER_NAME: ROOT / "scripts/install_open_water_addon.py",
                GUIDE_NAME: ROOT / "docs" / GUIDE_NAME,
            }
            for name, path in extras.items():
                (payload / name).write_bytes(path.read_bytes())
            manifest = {key: prepared[key] for key in (
                "period", "expected_months", "method_version", "scopes", "scientific_validation", "limitations")}
            manifest.update(schema="ai-su-open-water-addon/v1", files={
                path.relative_to(payload).as_posix(): {"bytes": path.stat().st_size, "sha256": sha256(path)}
                for path in sorted(payload.rglob("*")) if path.is_file()})
            (payload / "addon-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            staged_zip = stage / "delivery.zip"
            with zipfile.ZipFile(staged_zip, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=3, allowZip64=True) as archive:
                for path in sorted(payload.rglob("*")):
                    if path.is_file():
                        archive.write(path, "AI-SU_OPEN_WATER/" + path.relative_to(payload).as_posix())
                        if archive.fp.tell() > MAX_ZIP_BYTES:
                            raise ValueError("ADDON_ZIP_EXCEEDS_24GB")
            if staged_zip.stat().st_size > MAX_ZIP_BYTES:
                raise ValueError("ADDON_ZIP_EXCEEDS_24GB")
            checksum = sha256(staged_zip)
            # Same-filesystem exclusive publication: unlike POSIX rename/replace,
            # a hard link fails rather than overwriting a concurrently created file.
            os.link(staged_zip, output)
            created.append(output)
            contents = {sidecar: (checksum + "  " + output.name + "\n").encode("ascii"),
                        output.parent / INSTALLER_NAME: (payload / INSTALLER_NAME).read_bytes(),
                        output.parent / GUIDE_NAME: (payload / GUIDE_NAME).read_bytes()}
            for path, content in contents.items():
                with path.open("xb") as stream:
                    created.append(path)
                    stream.write(content)
            return {"archive": str(output.resolve()), "bytes": output.stat().st_size, "sha256": checksum,
                "expected_months": prepared["expected_months"], "scientific_validation": prepared["scientific_validation"],
                "includes_application_image": False, "includes_model_weights": False}
    except BaseException:
        # Only files exclusively created by this invocation are removed.
        for path in reversed(created):
            path.unlink(missing_ok=True)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(build(args.source, args.output), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
