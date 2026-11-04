from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "transfer" / "AI-SU-KazNU-incremental-20261022-v2"
OUTPUT_ZIP = OUTPUT_DIR / "AI-SU-KazNU-incremental-update-v2-20261022.zip"

PAYLOAD = (
    "backend/agent_hub/ai_su_local.py",
    "backend/agent_hub/test_ai_su_local.py",
    "backend/eo/surface_area.py",
    "backend/eo/test_surface_area.py",
    "docs/AI_SU_LOCAL_PROMPT_UPDATE_RU.md",
    "docs/INSTALL_KAZNU_INCREMENTAL_V2_RU.md",
    "frontend/e2e/agent-prompt-examples.spec.ts",
    "frontend/e2e/login-theme.spec.ts",
    "frontend/e2e/tabular-analytics.spec.ts",
    "frontend/src/components/ThemeToggle.tsx",
    "frontend/src/features/agent/promptExamples.test.mjs",
    "frontend/src/features/agent/promptExamples.ts",
    "frontend/src/features/analytics/clientId.test.mjs",
    "frontend/src/features/analytics/clientId.ts",
    "frontend/src/features/analytics/copy.ts",
    "frontend/src/features/analytics/labels.ts",
    "frontend/src/features/analytics/statistics.test.mjs",
    "frontend/src/features/analytics/statistics.ts",
    "frontend/src/features/analytics/TabularWorkbench.tsx",
    "frontend/src/features/analytics/types.ts",
    "frontend/src/features/analytics/workbench.css",
    "frontend/src/features/theme/initialTheme.test.mjs",
    "frontend/src/features/theme/initialTheme.ts",
    "frontend/src/pages/AgentWorkspace.css",
    "frontend/src/pages/AgentWorkspace.tsx",
    "frontend/src/pages/Analytics.tsx",
    "frontend/src/pages/Login.tsx",
    "frontend/src/styles.css",
    "scripts/apply_kaznu_incremental_v2.sh",
)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> None:
    entries: list[dict[str, object]] = []
    blobs: list[tuple[str, bytes]] = []
    for relative in PAYLOAD:
        source = ROOT / relative
        if not source.is_file():
            raise SystemExit(f"Required payload file is missing: {relative}")
        data = source.read_bytes()
        archive_path = str(PurePosixPath("AI-For-Energy") / PurePosixPath(relative))
        blobs.append((archive_path, data))
        entries.append({"path": archive_path, "bytes": len(data), "sha256": sha256(data)})

    checksum_text = "".join(f"{entry['sha256']}  {entry['path']}\n" for entry in entries)
    manifest = {
        "format": "ai-su-kaznu-incremental-v2",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "baseline": "AI-SU-KazNU-incremental-update-20261022.zip",
        "code_only": True,
        "satellite_archive_included": False,
        "secrets_included": False,
        "file_count": len(entries),
        "uncompressed_bytes": sum(int(entry["bytes"]) for entry in entries),
        "files": entries,
    }
    manifest_data = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    installer_data = (ROOT / "scripts/apply_kaznu_incremental_v2.sh").read_bytes()
    guide_data = (ROOT / "docs/INSTALL_KAZNU_INCREMENTAL_V2_RU.md").read_bytes()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with ZipFile(OUTPUT_ZIP, "w", compression=ZIP_DEFLATED, compresslevel=9) as bundle:
        for archive_path, data in blobs:
            bundle.writestr(archive_path, data)
        bundle.writestr("APPLY_UPDATE.sh", installer_data)
        bundle.writestr("INSTALL_RU.md", guide_data)
        bundle.writestr("SHA256SUMS", checksum_text.encode("utf-8"))
        bundle.writestr("MANIFEST.json", manifest_data)

    digest = sha256(OUTPUT_ZIP.read_bytes())
    checksum_path = OUTPUT_ZIP.with_suffix(OUTPUT_ZIP.suffix + ".sha256")
    checksum_path.write_text(f"{digest}  {OUTPUT_ZIP.name}\n", encoding="ascii")
    (OUTPUT_DIR / "MANIFEST.json").write_bytes(manifest_data)
    print(json.dumps({
        "zip": str(OUTPUT_ZIP),
        "bytes": OUTPUT_ZIP.stat().st_size,
        "sha256": digest,
        "files": len(entries),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
