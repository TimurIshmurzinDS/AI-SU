"""Build source/domain gap matrices and a Kazhydromet 2024+ asset inventory."""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

PARSER_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = PARSER_ROOT.parent
sys.path[:0] = [str(PARSER_ROOT), str(PROJECT_ROOT)]

from sqlalchemy import text

from backend.analytics.service import engine
from backend.source_inventory import ALIASES, source_inventory
from src.storage.catalog import AssetCatalog

START = date(2024, 1, 1)
AUDIT_ROOT = PARSER_ROOT / "storage/orchestration/audit"


def _normalized_source_url(value: str | None) -> str | None:
    if not value:
        return None
    parsed = urlsplit(str(value))
    host = (parsed.hostname or "").casefold()
    if host.startswith("www."):
        host = host[4:]
    path = unquote(parsed.path).rstrip("/")
    return f"{host}{path}" if host and path else None


def _office_viewer_target(value: str | None) -> str | None:
    if not value:
        return None
    parsed = urlsplit(str(value))
    if (parsed.hostname or "").casefold() != "view.officeapps.live.com":
        return None
    target = (parse_qs(parsed.query).get("src") or [None])[0]
    return _normalized_source_url(target)


def _json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}


def _jsonl(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    result = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                try:
                    result.append(json.loads(line))
                except ValueError:
                    continue
    return result


def _profile(asset) -> str:
    discovery = asset.metadata.get("discovery_metadata") or {}
    return str(discovery.get("source_profile") or asset.source_name or "").casefold()


def _source_assets(definition: dict, assets: list) -> list:
    names = {
        str(definition["source_id"]).casefold(),
        str(definition["name"]).casefold(),
        *(str(item).casefold() for item in ALIASES.get(definition["source_id"], set())),
    }
    return [asset for asset in assets if _profile(asset) in names or str(asset.source_name or "").casefold() in names]


def _stage(asset_id: str) -> dict:
    evidence = _json(PARSER_ROOT / "storage/evidence" / asset_id / "manifest.json")
    candidates = _jsonl(PARSER_ROOT / "storage/candidates" / asset_id / "facts.jsonl")
    validations = _jsonl(PARSER_ROOT / "storage/validated" / asset_id / "validated_facts.jsonl")
    canonical = _jsonl(PARSER_ROOT / "storage/canonical/assets" / asset_id / "canonical_facts.jsonl")
    canonical_manifest = _json(
        PARSER_ROOT / "storage/canonical/assets" / asset_id / "manifest.json"
    )
    valid = [row for row in validations if row.get("decision") == "VALIDATED"]
    return {
        "parsed": int(evidence.get("total_units") or 0),
        "evidence_counts": evidence.get("counts") or {},
        "tables": int((evidence.get("counts") or {}).get("table_row") or 0),
        "candidate": len(candidates),
        "validated": len(valid),
        "canonical": len(canonical),
        "canonical_stats": canonical_manifest.get("stats") or {},
        "candidates": candidates,
        "validations": validations,
    }


def _dwh_by_asset() -> dict[str, int]:
    with engine().connect() as connection:
        rows = connection.execute(text(
            "SELECT asset_id, COUNT(DISTINCT canonical_fact_id) "
            "FROM fact_provenance GROUP BY asset_id"
        ))
        return {str(row.asset_id): int(row[1]) for row in rows}


def _source_matrix(assets: list, dwh_by_asset: dict[str, int]) -> list[dict]:
    rows = []
    for definition in source_inventory():
        matched = _source_assets(definition, assets)
        stages = [_stage(asset.asset_id) for asset in matched]
        raw = len(matched)
        parsed_assets = sum(stage["parsed"] > 0 for stage in stages)
        candidate = sum(stage["candidate"] for stage in stages)
        validated = sum(stage["validated"] for stage in stages)
        canonical = sum(stage["canonical"] for stage in stages)
        unresolved = max(0, raw - parsed_assets) + int(definition.get("blocked_assets") or 0)
        rows.append({
            "source": definition["source_id"],
            "raw": raw,
            "parsed_assets": parsed_assets,
            "parsed_units": sum(stage["parsed"] for stage in stages),
            "normalized": int(definition.get("normalized_records") or 0),
            "basin_scoped": int(definition.get("basin_records") or 0),
            "scope_breakdown": definition.get("scope_breakdown") or {},
            "validated": validated,
            "canonical_matched": max(canonical, int(definition.get("canonical_entities") or 0)),
            "dwh": sum(dwh_by_asset.get(asset.asset_id, 0) for asset in matched) or int(definition.get("observations") or 0),
            "kg": int(definition.get("application_features") or 0),
            "spatial": int(definition.get("spatial_features") or 0),
            "application": int(definition.get("application_features") or 0),
            "unresolved": unresolved,
            "blocked": definition.get("blocker") or ("blocked assets" if definition.get("blocked_assets") else None),
            "status": definition.get("status"),
            "candidate_facts": candidate,
        })
    return rows


def _domain_matrix() -> list[dict]:
    gap = _json(PARSER_ROOT / "storage/orchestration/gap_matrix/latest.json")
    basin = _json(PARSER_ROOT / "storage/orchestration/basin_coverage/latest.json")
    dwh = basin.get("dwh") or {}
    kg = basin.get("kg") or {}
    gis = basin.get("gis") or {}
    categories = gis.get("categories") or {}
    by_type: dict[str, list[dict]] = defaultdict(list)
    for row in gap.get("matrix") or []:
        by_type[str(row["data_type"])].append(row)

    def facts(kind: str, field: str) -> int:
        return sum(int(row.get(field) or 0) for row in by_type[kind]
                   if row.get("source") not in {"combined", "kazhydromet-out-of-basin"})

    specs = {
        "HYDROPOSTS": ("hydroposts", dwh.get("stations"), dwh.get("stations_with_coordinates"), dwh.get("stations_with_observations"), categories.get("station")),
        "HPP": ("hpp", dwh.get("hpps"), dwh.get("hpps_with_coordinates"), dwh.get("hpps_with_any_generation"), categories.get("hpp")),
        "RIVERS": ("topology", (dwh.get("scope_entity_types") or {}).get("river"), categories.get("river"), None, categories.get("river")),
        "RESERVOIRS": ("reservoirs_lakes", dwh.get("reservoirs"), categories.get("reservoir"), None, categories.get("reservoir")),
        "LAKES": ("reservoirs_lakes", dwh.get("lakes"), categories.get("lake"), None, categories.get("lake")),
        "WATER_QUALITY": ("water_quality", facts("water_quality", "candidate"), 0, 0, 0),
        "HYDROLOGICAL_OBSERVATIONS": ("hydroposts", dwh.get("hydropost_observation_view_rows"), None, dwh.get("hydropost_observation_view_rows"), None),
        "ENERGY_GENERATION": ("generation", facts("generation", "dwh"), None, dwh.get("hpps_with_any_generation"), None),
        "CAPACITY": ("capacity", dwh.get("hpps_with_capacity"), None, dwh.get("hpps_with_capacity"), None),
        "TARIFF": ("tariffs", facts("tariffs", "dwh"), None, facts("tariffs", "dwh"), None),
        "WORKFORCE": ("workforce", facts("workforce", "dwh"), None, facts("workforce", "dwh"), None),
        "TOPOLOGY": ("topology", (dwh.get("scope_entity_types") or {}).get("river"), None, dwh.get("scope_entities"), kg.get("domain_relation_count")),
        "SPATIAL": ("spatial", gis.get("features"), gis.get("features"), None, gis.get("features")),
        "EO": ("eo", facts("eo", "gis"), facts("eo", "gis"), None, facts("eo", "gis")),
    }
    result = []
    for name, (kind, total, coordinates, observations, application) in specs.items():
        total_i = int(total or 0)
        application_i = int(application or 0)
        result.append({
            "domain": name,
            "total_known": total_i,
            "facts_2024_plus": facts(kind, "dwh"),
            "with_identity": total_i if name not in {"WATER_QUALITY"} else 0,
            "with_coordinates": None if coordinates is None else int(coordinates or 0),
            "with_observations": None if observations is None else int(observations or 0),
            "with_provenance": facts(kind, "dwh"),
            "application_ready": application_i,
            "missing": max(0, total_i - application_i) if application is not None else None,
        })
    return result


def _kazhydromet_inventory(assets: list, dwh_by_asset: dict[str, int]) -> dict:
    matched = [asset for asset in assets if _profile(asset) == "kazhydromet" and asset.publication_date and asset.publication_date >= START]
    sha_counts = Counter(asset.sha256 for asset in matched if asset.sha256)
    direct_url_assets: dict[str, list] = defaultdict(list)
    for item in matched:
        normalized_url = _normalized_source_url(item.source_url)
        if normalized_url and _office_viewer_target(item.source_url) is None:
            direct_url_assets[normalized_url].append(item)
    def closure_score(asset_id: str) -> tuple[int, int, int, int]:
        paths = (
            PARSER_ROOT / "storage/canonical/assets" / asset_id / "canonical_facts.jsonl",
            PARSER_ROOT / "storage/validated" / asset_id / "validated_facts.jsonl",
            PARSER_ROOT / "storage/candidates" / asset_id / "facts.jsonl",
            PARSER_ROOT / "storage/evidence" / asset_id / "evidence.jsonl",
        )
        return tuple(path.stat().st_size if path.is_file() else 0 for path in paths)

    grouped: dict[str, list] = defaultdict(list)
    for asset in matched:
        if asset.sha256:
            grouped[asset.sha256].append(asset)
    primary_by_sha = {
        sha: max(group, key=lambda item: (closure_score(item.asset_id), item.publication_date, item.asset_id)).asset_id
        for sha, group in grouped.items()
    }
    rows = []
    category_counts: Counter[str] = Counter()
    partial_reason_counts: Counter[str] = Counter()
    for asset in sorted(matched, key=lambda item: (item.publication_date, item.asset_id)):
        stage = _stage(asset.asset_id)
        candidates = [row.get("candidate") or row for row in stage["candidates"]]
        stations = sorted({str(row.get("entity_raw")) for row in candidates if row.get("entity_type") == "hydrological_station"})
        parameters = sorted({str(row.get("parameter")) for row in candidates if row.get("parameter")})
        product = str(((asset.metadata.get("discovery_metadata") or {}).get("kazhydromet_product") or asset.metadata.get("kazhydromet_product") or "unknown"))
        viewer_target = _office_viewer_target(asset.source_url)
        viewer_counterparts = direct_url_assets.get(viewer_target or "", [])
        duplicate_of = None
        if viewer_counterparts:
            duplicate_of = max(
                viewer_counterparts,
                key=lambda item: (closure_score(item.asset_id), item.publication_date, item.asset_id),
            ).asset_id
        if asset.sha256 and sha_counts[asset.sha256] > 1 and primary_by_sha[asset.sha256] != asset.asset_id:
            category = "DUPLICATE"
            reason = "duplicate sha256"
            duplicate_of = primary_by_sha[asset.sha256]
        elif duplicate_of is not None:
            category = "DUPLICATE"
            reason = "office viewer wrapper of exact registered source URL"
        elif (
            str(asset.source_url or "").rstrip("/").casefold().endswith("/pages/404.php")
            and str(asset.original_filename or "").casefold() == "404.php"
        ):
            category = "BLOCKED_SOURCE_OBJECT"
            reason = "registered document URL resolved to a persisted HTTP 404 response"
        elif (
            stage["canonical"] == 0
            and int(stage["canonical_stats"].get("pre_scope_canonical_facts") or 0) > 0
            and int(stage["canonical_stats"].get("scope_filtered_out") or 0)
            == int(stage["canonical_stats"].get("pre_scope_canonical_facts") or 0)
        ):
            category = "NO_RELEVANT_DATA"
            reason = "NO_EXPLICIT_ILE_BALKHASH_ENTITY_AFTER_SCOPE_FILTER"
        elif (
            stage["canonical"] == 0
            and product == "hydrology_daily"
            and int(stage["evidence_counts"].get("image") or 0) > 0
        ):
            category = "BLOCKED_OCR_LAYOUT"
            reason = "representative multi-date OCR validation did not reconstruct deterministic daily-table rows"
        elif (
            stage["canonical"] == 0
            and product == "unknown"
            and int(stage["evidence_counts"].get("ocr_text_block") or 0) > 0
        ):
            category = "BLOCKED_OCR_NO_SEMANTIC_ROWS"
            reason = "full OCR completed but produced no validated canonical hydrology/reservoir row"
        elif stage["parsed"] == 0:
            category = "UNPARSED" if str(asset.detected_format) != "unknown" else "UNSUPPORTED_FORMAT"
            reason = "; ".join(asset.warnings) or "no evidence units"
        elif product.startswith("surface_water_quality_") and stage["canonical"] == 0:
            category = "PARTIALLY_PARSED"
            reason = "WATER_QUALITY_EXPLICIT_TABLE_VALIDATION_NOT_PROJECTED"
        elif stage["candidate"] == 0:
            category = "NO_RELEVANT_DATA"
            reason = "parsed but no candidate facts"
        elif stage["canonical"] > 0 and stage["validated"] > 0:
            category = "FULLY_PARSED"
            reason = None
        else:
            category = "PARTIALLY_PARSED"
            reason = {
                "mountain_rivers_hydrometeorology": "MOUNTAIN_RIVER_LAYOUT_NOT_CANONICALIZED",
                "hydrology_daily": "GENERIC_DAILY_TABLE_RESIDUALS_NOT_CANONICALIZED",
                "unknown": "GENERIC_SCHEMA_NOT_MAPPED",
            }.get(product, "CANDIDATES_NOT_FULLY_VALIDATED_OR_CANONICALIZED")
        category_counts[category] += 1
        if category == "PARTIALLY_PARSED":
            partial_reason_counts[str(reason)] += 1
        rows.append({
            "asset_id": asset.asset_id,
            "date": asset.publication_date.isoformat(),
            "document_type": product,
            "format": str(asset.detected_format),
            "parsed": stage["parsed"] > 0,
            "evidence_units": stage["parsed"],
            "table_rows_detected": stage["tables"],
            "candidate_facts": stage["candidate"],
            "validated_facts": stage["validated"],
            "canonical_facts": stage["canonical"],
            "dwh_rows": dwh_by_asset.get(asset.asset_id, 0),
            "stations_found": stations,
            "parameters_found": parameters,
            "category": category,
            "quarantine_reason": reason,
            "duplicate_of": duplicate_of,
            "office_viewer_target": viewer_target,
        })
    return {"window_start": START.isoformat(), "asset_count": len(rows), "category_counts": dict(category_counts),
            "partial_reason_counts": dict(partial_reason_counts), "assets": rows}


def _markdown(source_rows: list[dict], domain_rows: list[dict], kaz: dict) -> str:
    lines = ["# Ile-Balkhash evidence gap matrix", "", f"Generated: {datetime.now(timezone.utc).isoformat()}", "", "## Sources", "",
             "| Source | Raw | Parsed | Normalized | Basin | Validated | Canonical | DWH | KG | Spatial | Application | Unresolved | Status |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
    for row in source_rows:
        lines.append("| {source} | {raw} | {parsed_assets} | {normalized} | {basin_scoped} | {validated} | {canonical_matched} | {dwh} | {kg} | {spatial} | {application} | {unresolved} | {status} |".format(**row))
    lines += ["", "## Domains", "", "| Domain | Total known | 2024+ | Identity | Coordinates | Observations | Provenance | Application | Missing |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for row in domain_rows:
        display = {key: ("n/a" if value is None else value) for key, value in row.items()}
        lines.append("| {domain} | {total_known} | {facts_2024_plus} | {with_identity} | {with_coordinates} | {with_observations} | {with_provenance} | {application_ready} | {missing} |".format(**display))
    lines += ["", "## Kazhydromet 2024+ asset closure", "", f"Assets: {kaz['asset_count']}", "", "```json", json.dumps(kaz["category_counts"], ensure_ascii=False, indent=2), "```", ""]
    return "\n".join(lines)


def main() -> int:
    AUDIT_ROOT.mkdir(parents=True, exist_ok=True)
    assets = list(AssetCatalog().iter_assets())
    dwh_by_asset = _dwh_by_asset()
    sources = _source_matrix(assets, dwh_by_asset)
    domains = _domain_matrix()
    kaz = _kazhydromet_inventory(assets, dwh_by_asset)
    payload = {"generated_at": datetime.now(timezone.utc).isoformat(), "scope": "Ile-Balkhash Basin", "window_start": START.isoformat(), "sources": sources, "domains": domains}
    (AUDIT_ROOT / "gap_matrix.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (AUDIT_ROOT / "gap_matrix.md").write_text(_markdown(sources, domains, kaz), encoding="utf-8")
    (AUDIT_ROOT / "kazhydromet_2024_asset_inventory.json").write_text(json.dumps(kaz, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"artifacts": [str(AUDIT_ROOT / name) for name in ("gap_matrix.json", "gap_matrix.md", "kazhydromet_2024_asset_inventory.json")], "kazhydromet": {key: value for key, value in kaz.items() if key != "assets"}}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
