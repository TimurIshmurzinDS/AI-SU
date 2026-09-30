"""Build the explicit, reviewable deletion plan for obsolete root reports."""

from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "release" / "deletion_plan.json"
OBSOLETE_REPORTS = (
    "adaptive_cross_store_fixes_validation.txt",
    "adaptive_cross_store_validation_5cases.txt",
    "AI_AGENTS_FULL_DESCRIPTION_2026-09-07.txt",
    "before_antigravity.patch",
    "COPERNICUS_CREDENTIAL_INTEGRATION_REPORT.txt",
    "DATA_INGESTION_EO_INTEGRATION_REPORT.txt",
    "DATA_INGESTION_EO_INTEGRATION_SUMMARY.json",
    "DOCKER_TRANSFER_README.txt",
    "EARTH_OBSERVATION_QGIS_IMPLEMENTATION_REPORT.txt",
    "EO_REAL_DATA_VALIDATION_REPORT.txt",
    "FINAL_DATA_KG_REPORT_2026-09-04.md",
    "HYDRO_DATA_INGESTION_WAVE1_REPORT.txt",
    "HYDRO_DATA_INGESTION_WAVE1_SUMMARY.json",
    "PAGES_I18N_AUDIT.txt",
    "PROJECT_FULL_ANALYSIS_GENERAL_AND_SCIENTIFIC_2026-09-11.txt",
    "PROJECT_FULL_DESCRIPTION_CURRENT_2026-09-15.txt",
    "PROJECT_FULL_DESCRIPTION_SCIENTIFIC_2026-09-11.txt",
    "PROJECT_FULL_STATUS_REPORT_2026-09-15.md",
    "PROJECT_FULL_SUMMARY_2026-09-05.txt",
    "SCIENTIFIC_DEPTH_V2_AND_GRAPH_UX_REPORT.txt",
    "TEMPORAL_DATA_COVERAGE_2026-09-07.md",
    "TOMORROW_DEMO_READINESS_REPORT.txt",
)


def manifest_references(name: str) -> list[str]:
    result = subprocess.run(
        ["git", "grep", "-l", "-F", "--", name, "--", "*manifest*", "release/**"],
        cwd=ROOT,
        text=True,
        capture_output=True,
    )
    return [line for line in result.stdout.splitlines() if line]


def main() -> None:
    entries = []
    for relative in OBSOLETE_REPORTS:
        path = ROOT / relative
        references = manifest_references(relative)
        exists = path.is_file()
        entries.append({
            "path": relative,
            "size": path.stat().st_size if exists else 0,
            "reason": "Superseded internal report/debug artifact; current public state is documented in README and compact manifests.",
            "referenced_by_manifest": bool(references),
            "manifest_references": references,
            "deletion_safe": exists and not references,
        })
    payload = {
        "schema": "ai-energy-deletion-plan/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "scope": "obsolete root-level reports only",
        "active_model_artifacts_touched": False,
        "entries": entries,
        "safe_bytes": sum(x["size"] for x in entries if x["deletion_safe"]),
        "unsafe_count": sum(not x["deletion_safe"] for x in entries),
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": "release/deletion_plan.json", "safe_bytes": payload["safe_bytes"], "unsafe_count": payload["unsafe_count"]}, indent=2))


if __name__ == "__main__":
    main()
