"""Finish incomplete per-asset processing stages for a registered source.

This is intentionally a repair runner rather than another ingestion path: it
uses the same candidate, validation, canonical and DWH services as the CLI and
only executes stages whose persisted output is missing.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse


PARSER_ROOT = Path(__file__).resolve().parents[1]
if str(PARSER_ROOT) not in sys.path:
    sys.path.insert(0, str(PARSER_ROOT))

from src.canonical.service import CanonicalizationService
from src.dwh.service import DWHService
from src.facts.service import CandidateFactService
from src.storage.catalog import AssetCatalog
from src.validation.service import ValidationService


def _exists(layer: str, asset_id: str) -> bool:
    names = {
        "candidate": "facts.jsonl",
        "validation": "validated_facts.jsonl",
        "canonical": "canonical_facts.jsonl",
    }
    roots = {
        "candidate": PARSER_ROOT / "storage" / "candidates",
        "validation": PARSER_ROOT / "storage" / "validated",
        "canonical": PARSER_ROOT / "storage" / "canonical" / "assets",
    }
    return (roots[layer] / asset_id / names[layer]).is_file()


def _metadata_only(asset_id: str) -> bool:
    path = PARSER_ROOT / "storage" / "candidates" / asset_id / "manifest.json"
    if not path.is_file():
        return False
    payload = json.loads(path.read_text(encoding="utf-8"))
    facts = int(payload.get("fact_count") or 0)
    metadata = int(
        (((payload.get("channel_stats") or {}).get("facts_by_channel") or {}).get("metadata"))
        or 0
    )
    return facts == metadata


def _product(asset) -> str:
    metadata = asset.metadata or {}
    discovery = metadata.get("discovery_metadata") or {}
    return str(
        metadata.get("kazhydromet_product")
        or discovery.get("kazhydromet_product")
        or "legacy"
    )


def _assets_for_source(source: str) -> list:
    wanted = source.casefold().strip()
    aliases = {
        "kegoc": {"kegoc"},
        "samruk-energy": {"samruk-energy-hydro", "samruk_energy"},
        "korem / ministry of energy": {"korem-hydro-auctions", "korem"},
        "global hydropower tracker": {"gem-hydropower", "global_hydropower_tracker"},
    }
    wanted_names = {wanted, *aliases.get(wanted, set())}
    result = []
    for asset in AssetCatalog().iter_assets():
        discovery = (asset.metadata or {}).get("discovery_metadata") or {}
        profile = str(discovery.get("source_profile") or "").casefold().strip()
        source_name = str(asset.source_name or "").casefold().strip()
        if source_name in wanted_names or profile in wanted_names:
            result.append(asset)
    return result


def _scope_decision(asset, scope: str | None) -> tuple[bool, str]:
    source = str(asset.source_name or "").casefold()
    profile = str(
        ((asset.metadata or {}).get("discovery_metadata") or {}).get("source_profile")
        or ""
    ).casefold()
    if (
        (source == "kegoc" or profile == "kegoc")
        and str(asset.detected_mime or "").casefold() == "application/msword"
        and str(asset.detected_format.value).casefold() == "xls"
    ):
        return False, "BLOCKED_LEGACY_MSWORD_NO_BINARY_DOC_PARSER"
    if scope != "ile-balkhash" or source != "kazhydromet":
        return True, "IN_SCOPE"
    product = _product(asset).casefold()
    region = str(asset.region_hint or "").casefold()
    hostname = (urlparse(str(asset.source_url or "")).hostname or "").casefold()
    if (
        product == "mountain_rivers_hydrometeorology"
        and (hostname == "view.officeapps.live.com" or asset.original_filename.casefold() == "view.aspx")
    ):
        return False, "DUPLICATE_OFFICE_VIEWER_WRAPPER"
    if "zhambyl" in region:
        return False, "OUT_OF_BASIN_SOURCE_REGION_ZHAMBYL"
    return True, "IN_SCOPE_OR_REQUIRES_ROW_FILTER"


def run(
    source: str,
    *,
    retry_existing: bool = False,
    scope: str | None = None,
    product: str | None = None,
    metadata_only: bool = False,
    dedupe_sha: bool = False,
) -> dict:
    all_assets = _assets_for_source(source)
    decisions = {asset.asset_id: _scope_decision(asset, scope) for asset in all_assets}
    if dedupe_sha:
        by_sha: dict[str, list] = {}
        for asset in all_assets:
            if decisions[asset.asset_id][0] and asset.sha256:
                by_sha.setdefault(asset.sha256, []).append(asset)
        for copies in by_sha.values():
            if len(copies) < 2:
                continue
            winner = max(
                copies,
                key=lambda asset: (
                    _exists("canonical", asset.asset_id),
                    _exists("validation", asset.asset_id),
                    _exists("candidate", asset.asset_id),
                    asset.retrieved_at,
                ),
            )
            for asset in copies:
                if asset.asset_id != winner.asset_id:
                    decisions[asset.asset_id] = (
                        False,
                        f"DUPLICATE_SHA256_OF:{winner.asset_id}",
                    )
    assets = [asset for asset in all_assets if decisions[asset.asset_id][0]]
    if product:
        assets = [asset for asset in assets if _product(asset).casefold() == product.casefold()]
    if metadata_only:
        assets = [asset for asset in assets if _metadata_only(asset.asset_id)]
    facts = CandidateFactService()
    validation = ValidationService()
    canonical = CanonicalizationService()
    dwh = DWHService()
    report = {
        "source": source,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "raw_asset_count": len(all_assets),
        "selected_asset_count": len(assets),
        "product_filter": product,
        "metadata_only_filter": metadata_only,
        "products": dict(Counter(_product(asset) for asset in all_assets)),
        "scope_decisions": dict(Counter(reason for selected, reason in decisions.values() if not selected)),
        "excluded_assets": [
            {"asset_id": asset.asset_id, "reason": decisions[asset.asset_id][1]}
            for asset in all_assets
            if not decisions[asset.asset_id][0]
        ],
        "stages": Counter(),
        "errors": [],
    }

    for index, asset in enumerate(assets, 1):
        asset_id = asset.asset_id
        try:
            changed = False
            if retry_existing or not _exists("candidate", asset_id):
                facts.build_asset(asset_id)
                report["stages"]["candidate_built"] += 1
                changed = True
            else:
                report["stages"]["candidate_existing"] += 1

            if retry_existing or not _exists("validation", asset_id):
                validation.validate_asset(asset_id)
                report["stages"]["validation_built"] += 1
                changed = True
            else:
                report["stages"]["validation_existing"] += 1

            if retry_existing or not _exists("canonical", asset_id):
                canonical.build_asset(asset_id)
                report["stages"]["canonical_built"] += 1
                changed = True
            else:
                report["stages"]["canonical_existing"] += 1

            if changed or retry_existing:
                loaded = dwh.load_asset(asset_id)
                if loaded.status == "failed":
                    raise RuntimeError(loaded.message)
                report["stages"]["dwh_loaded"] += 1
                report["stages"]["dwh_facts"] += loaded.loaded_facts
                report["stages"]["dwh_provenance"] += loaded.loaded_provenance
            else:
                report["stages"]["dwh_existing"] += 1
        except Exception as exc:  # preserve the rest of the source backlog
            report["stages"]["failed_assets"] += 1
            report["errors"].append({
                "asset_id": asset_id,
                "product": _product(asset),
                "error": f"{type(exc).__name__}: {exc}",
            })
        if index % 50 == 0 or index == len(assets):
            print(
                f"[{source}] {index}/{len(assets)} "
                f"failed={report['stages']['failed_assets']}",
                flush=True,
            )

    report["stages"] = dict(report["stages"])
    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    output_dir = PARSER_ROOT / "storage" / "orchestration" / "source_closure"
    output_dir.mkdir(parents=True, exist_ok=True)
    safe_name = source.casefold().replace(" ", "_").replace("/", "_")
    output = output_dir / f"{safe_name}.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    report["report_path"] = str(output)
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True)
    parser.add_argument("--retry-existing", action="store_true")
    parser.add_argument("--scope", choices=("ile-balkhash",))
    parser.add_argument("--product")
    parser.add_argument("--metadata-only", action="store_true")
    parser.add_argument("--dedupe-sha", action="store_true")
    args = parser.parse_args()
    result = run(
        args.source,
        retry_existing=args.retry_existing,
        scope=args.scope,
        product=args.product,
        metadata_only=args.metadata_only,
        dedupe_sha=args.dedupe_sha,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
