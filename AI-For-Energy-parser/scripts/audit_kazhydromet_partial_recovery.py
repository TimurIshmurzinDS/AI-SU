"""Classify Kazhydromet partial assets by deterministic recovery blocker."""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

PARSER_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PARSER_ROOT))

AUDIT = PARSER_ROOT / "storage/orchestration/audit"
HYDRO_PARAMETERS = {
    "water_level", "water_level_change", "critical_level", "discharge", "water_state",
    "inflow", "release", "normal_level", "normal_volume", "actual_level", "actual_volume",
    "reservoir_level", "reservoir_volume",
}


def read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def read_jsonl(path: Path) -> list[dict]:
    rows = []
    if not path.is_file():
        return rows
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            try:
                rows.append(json.loads(line))
            except ValueError:
                pass
    return rows


def complete_hydrology_candidate(row: dict) -> bool:
    return bool(
        row.get("entity_raw")
        and row.get("parameter") in HYDRO_PARAMETERS
        and row.get("observation_date")
        and row.get("value") is not None
        and (row.get("unit") or row.get("parameter") == "water_state")
        and row.get("evidence")
    )


def classify(asset: dict, candidate_rows: list[dict], validations: list[dict], evidence: dict) -> str:
    reason = str(asset.get("quarantine_reason") or "")
    warning_text = " ".join(str(item) for item in evidence.get("warnings") or []).casefold()
    pending = evidence.get("pending_channels") or {}
    evidence_counts = evidence.get("counts") or {}
    source_urls = {
        str(row.get("value") or "").casefold()
        for row in candidate_rows
        if row.get("parameter") == "source_url"
    }
    if "WATER_QUALITY" in reason:
        return "PARTIAL_PARAMETER_MAPPING"
    # Microsoft Office viewer pages contain only a link to the real document.
    # They are lineage wrappers, not a second copy of the hydrology table.
    if any("view.officeapps.live.com" in url for url in source_urls):
        return "PARTIAL_DUPLICATE_AMBIGUITY"
    if "corrupt" in warning_text or "damaged" in warning_text:
        return "PARTIAL_CORRUPTED_FILE"
    # Image-only PDF pages and OCR blocks must remain evidence until a table row
    # can be reconstructed and validated deterministically.
    if (
        pending.get("vision_images")
        or pending.get("ocr_text")
        or evidence_counts.get("image", 0) > 0
        or evidence_counts.get("ocr_text_block", 0) > 0
    ):
        return "PARTIAL_OCR"
    issue_codes = Counter(
        issue.get("code")
        for row in validations
        for issue in (row.get("issues") or [])
        if issue.get("code")
    )
    if any("ENTITY" in str(code) for code in issue_codes):
        return "PARTIAL_ENTITY_RESOLUTION"
    if any("DATE" in str(code) for code in issue_codes):
        return "PARTIAL_DATE_SEMANTICS"
    if any("UNIT" in str(code) or "PARAMETER" in str(code) for code in issue_codes):
        return "PARTIAL_PARAMETER_MAPPING"
    if asset.get("document_type") in {"hydrology_daily", "mountain_rivers_hydrometeorology"}:
        return "PARTIAL_TABLE_LAYOUT"
    if asset.get("table_rows_detected", 0) == 0 and asset.get("format") in {"doc", "xls", "zip", "unknown"}:
        return "PARTIAL_UNSUPPORTED_EMBEDDED_OBJECT"
    if asset.get("table_rows_detected", 0) > 0:
        return "PARTIAL_TABLE_LAYOUT"
    if not candidate_rows or all(row.get("domain") == "source_metadata" for row in candidate_rows):
        return "PARTIAL_OTHER"
    return "PARTIAL_OTHER"


def main() -> int:
    inventory = read_json(AUDIT / "kazhydromet_2024_asset_inventory.json")
    assets = [row for row in inventory.get("assets") or [] if row.get("category") == "PARTIALLY_PARSED"]
    groups: dict[str, dict] = defaultdict(lambda: {
        "assets": 0, "candidate_facts": 0, "recoverable_facts": 0,
        "stations": set(), "parameters": set(), "source_reasons": Counter(),
        "validation_issues": Counter(), "asset_ids": [],
    })
    details = []
    for asset in assets:
        asset_id = str(asset["asset_id"])
        candidates = read_jsonl(PARSER_ROOT / "storage/candidates" / asset_id / "facts.jsonl")
        validations = read_jsonl(PARSER_ROOT / "storage/validated" / asset_id / "validated_facts.jsonl")
        evidence = read_json(PARSER_ROOT / "storage/evidence" / asset_id / "manifest.json")
        category = classify(asset, candidates, validations, evidence)
        recoverable = [row for row in candidates if complete_hydrology_candidate(row)]
        stations = {str(row.get("entity_raw")) for row in recoverable if row.get("entity_raw")}
        parameters = {str(row.get("parameter")) for row in recoverable if row.get("parameter")}
        issues = Counter(
            issue.get("code")
            for row in validations
            for issue in (row.get("issues") or [])
            if issue.get("code")
        )
        group = groups[category]
        group["assets"] += 1
        group["candidate_facts"] += len(candidates)
        group["recoverable_facts"] += len(recoverable)
        group["stations"].update(stations)
        group["parameters"].update(parameters)
        group["source_reasons"][str(asset.get("quarantine_reason"))] += 1
        group["validation_issues"].update(issues)
        group["asset_ids"].append(asset_id)
        details.append({
            "asset_id": asset_id, "date": asset.get("date"), "document_type": asset.get("document_type"),
            "format": asset.get("format"), "partial_category": category,
            "source_reason": asset.get("quarantine_reason"), "candidate_facts": len(candidates),
            "recoverable_facts": len(recoverable), "stations": sorted(stations),
            "parameters": sorted(parameters), "validation_issues": dict(issues),
            "estimated_benefit": "HIGH" if len(recoverable) >= 20 else "MEDIUM" if recoverable else "NONE",
        })

    explanations = {
        "PARTIAL_TABLE_LAYOUT": "Hydrological table is present, but the persisted structured layout was not fully canonicalized; only complete deterministic rows are recoverable.",
        "PARTIAL_OCR": "OCR/native layout evidence is incomplete; OCR remains evidence only and rows require deterministic reconstruction.",
        "PARTIAL_ENTITY_RESOLUTION": "Candidate hydrology facts exist but station identity is not uniquely resolved.",
        "PARTIAL_PARAMETER_MAPPING": "Parameters or water-quality granularity require a validated ontology/model before projection.",
        "PARTIAL_DATE_SEMANTICS": "Observation/reporting date cannot yet be proven.",
        "PARTIAL_SCOPE": "Basin membership is unresolved without a source-backed entity or spatial link.",
        "PARTIAL_DUPLICATE_AMBIGUITY": "Duplicate lineage does not identify a unique primary asset.",
        "PARTIAL_UNSUPPORTED_EMBEDDED_OBJECT": "The local file/container has no supported structured table extraction path.",
        "PARTIAL_CORRUPTED_FILE": "The local source file is damaged or structurally unreadable.",
        "PARTIAL_OTHER": "Only generic metadata/no recoverable hydrological row is currently available.",
    }
    output_groups = []
    for name in (
        "PARTIAL_TABLE_LAYOUT", "PARTIAL_OCR", "PARTIAL_ENTITY_RESOLUTION",
        "PARTIAL_PARAMETER_MAPPING", "PARTIAL_DATE_SEMANTICS", "PARTIAL_SCOPE",
        "PARTIAL_DUPLICATE_AMBIGUITY", "PARTIAL_UNSUPPORTED_EMBEDDED_OBJECT",
        "PARTIAL_CORRUPTED_FILE", "PARTIAL_OTHER",
    ):
        group = groups.get(name) or {
            "assets": 0, "candidate_facts": 0, "recoverable_facts": 0,
            "stations": set(), "parameters": set(), "source_reasons": Counter(),
            "validation_issues": Counter(), "asset_ids": [],
        }
        output_groups.append({
            "category": name, "assets": group["assets"],
            "candidate_facts": group["candidate_facts"], "recoverable_facts": group["recoverable_facts"],
            "stations": len(group["stations"]), "station_names": sorted(group["stations"]),
            "parameters": sorted(group["parameters"]),
            "estimated_benefit": group["recoverable_facts"],
            "reason": explanations[name], "source_reasons": dict(group["source_reasons"]),
            "validation_issues": dict(group["validation_issues"]), "asset_ids": group["asset_ids"],
        })
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(), "scope": "Ile-Balkhash Basin",
        "window_start": "2024-01-01", "partial_assets": len(assets),
        "groups": output_groups, "assets": details,
    }
    (AUDIT / "kazhydromet_partial_recovery.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    lines = ["# Kazhydromet 2024+ partial recovery", "", f"Partial assets: {len(assets)}", "",
             "| Category | Assets | Candidates | Structurally recoverable | Stations | Parameters | Reason |",
             "|---|---:|---:|---:|---:|---|---|"]
    for group in output_groups:
        lines.append(f"| {group['category']} | {group['assets']} | {group['candidate_facts']} | {group['recoverable_facts']} | {group['stations']} | {', '.join(group['parameters'])} | {group['reason']} |")
    (AUDIT / "kazhydromet_partial_recovery.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"partial_assets": len(assets), "groups": [{k: g[k] for k in ("category", "assets", "candidate_facts", "recoverable_facts", "stations", "parameters")} for g in output_groups]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
