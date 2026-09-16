from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

from src.canonical.service import CanonicalizationService
from src.dwh.service import DWHService
from src.dwh.temporal_views import refresh_temporal_views
from src.facts.service import CandidateFactService
from src.sources.temporal_window import clamp_to_current_window
from src.storage.catalog import AssetCatalog
from src.validation.service import ValidationService


STATE_PATH = Path("storage/hydrology/ibb_temporal_state.json")
REPORT_DIR = Path("storage/hydrology/reports")
REGIONS = {"almaty", "jetisu"}
SUPPORTED_FORMATS = {"pdf", "docx", "xls", "xlsx"}


def _load_state() -> dict:
    if not STATE_PATH.exists():
        return {"version": 1, "assets": {}}
    try:
        payload = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        payload.setdefault("assets", {})
        for item in payload["assets"].values():
            if item.get("status") == "no_temporal_facts":
                item["status"] = "complete_no_temporal_facts"
        return payload
    except Exception:
        return {"version": 1, "assets": {}}


def _save_state(state: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(
        json.dumps(state, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )


def _product(asset) -> str:
    discovery = asset.metadata.get("discovery_metadata") or {}
    return str(
        discovery.get("kazhydromet_product")
        or asset.metadata.get("kazhydromet_product")
        or "hydrology_daily"
    ).casefold()


def select_assets(start: date, end: date) -> list:
    by_url = {}
    for asset in AssetCatalog().find_by_source("kazhydromet"):
        if (
            asset.publication_date is None
            or not start <= asset.publication_date <= end
            or str(asset.region_hint or "").casefold().strip() not in REGIONS
            or _product(asset) != "hydrology_daily"
            or asset.detected_format.value not in SUPPORTED_FORMATS
        ):
            continue
        key = asset.source_url or asset.asset_id
        previous = by_url.get(key)
        if previous is None or asset.retrieved_at > previous.retrieved_at:
            by_url[key] = asset
    return sorted(
        by_url.values(),
        key=lambda item: (item.publication_date, item.region_hint or "", item.asset_id),
        reverse=True,
    )


def run(
    *,
    from_date: date,
    to_date: date,
    max_assets: int | None = None,
    reprocess: bool = False,
) -> dict:
    start, end = clamp_to_current_window(from_date, to_date)
    assets = select_assets(start, end)
    if max_assets:
        assets = assets[:max_assets]

    state = _load_state()
    candidates = CandidateFactService()
    validation = ValidationService()
    canonical = CanonicalizationService()
    dwh = DWHService()
    stats = Counter(selected=len(assets))
    errors = {}
    by_year = Counter()

    for index, asset in enumerate(assets, start=1):
        previous = state["assets"].get(asset.asset_id) or {}
        if previous.get("status") in {
            "complete",
            "complete_no_temporal_facts",
        } and not reprocess:
            stats["already_complete"] += 1
            continue
        try:
            (
                candidate_facts,
                _outputs,
                _candidate_stats,
                _warnings,
                _pending_channels,
            ) = candidates.build_asset(asset.asset_id)
            temporal_candidates = [
                item
                for item in candidate_facts
                if item.domain in {"hydrology", "reservoir"}
            ]
            if not temporal_candidates:
                status = "complete_no_temporal_facts"
                stats["no_temporal_facts"] += 1
            else:
                validation.validate_asset(asset.asset_id)
                canonical_facts, _outputs, _canonical_stats = canonical.build_asset(
                    asset.asset_id
                )
                temporal_canonical = [
                    item
                    for item in canonical_facts
                    if item.domain in {"hydrology", "reservoir"}
                ]
                loaded = dwh.load_asset(asset.asset_id)
                status = "complete"
                stats["processed"] += 1
                stats["candidate_facts"] += len(temporal_candidates)
                stats["canonical_facts"] += len(temporal_canonical)
                stats["dwh_facts"] += loaded.loaded_facts
                by_year[asset.publication_date.year] += loaded.loaded_facts

            state["assets"][asset.asset_id] = {
                "status": status,
                "publication_date": asset.publication_date.isoformat(),
                "region": asset.region_hint,
                "source_url": asset.source_url,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
        except Exception as exc:
            stats["failed"] += 1
            errors[asset.asset_id] = f"{type(exc).__name__}: {exc}"
            state["assets"][asset.asset_id] = {
                "status": "failed",
                "error": errors[asset.asset_id],
                "publication_date": asset.publication_date.isoformat(),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }

        _save_state(state)
        if index % 10 == 0 or index == len(assets):
            print(
                f"[IBB HYDROLOGY] {index}/{len(assets)} "
                f"processed={stats['processed']} failed={stats['failed']}"
            )

    _save_state(state)
    view_counts = refresh_temporal_views()
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "window": {"from": start.isoformat(), "to": end.isoformat()},
        "regions": sorted(REGIONS),
        "stats": dict(stats),
        "dwh_facts_by_year_this_run": dict(sorted(by_year.items())),
        "application_views": view_counts,
        "errors": errors,
    }
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORT_DIR / f"ibb_temporal_{datetime.now():%Y%m%d_%H%M%S}.json"
    path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps({**report, "report_path": str(path)}, ensure_ascii=False, indent=2))
    return report


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Project Ili-Balkhash regional Kazhydromet assets to Canonical/DWH."
    )
    parser.add_argument("--from-date", default=date(date.today().year - 2, 1, 1).isoformat())
    parser.add_argument("--to-date", default=date.today().isoformat())
    parser.add_argument("--max-assets", type=int)
    parser.add_argument("--reprocess", action="store_true")
    args = parser.parse_args()
    run(
        from_date=date.fromisoformat(args.from_date),
        to_date=date.fromisoformat(args.to_date),
        max_assets=args.max_assets,
        reprocess=args.reprocess,
    )


if __name__ == "__main__":
    main()
