"""Registry-driven acquisition/finalization stage for the production runner."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from pathlib import Path


@dataclass
class Stage:
    source: str
    name: str
    command: list[str]
    required: bool = True
    status: str = "PENDING"
    return_code: int | None = None
    duration_seconds: float = 0.0
    blocker: str | None = None


def _cli(*args: str) -> list[str]:
    return [sys.executable, "-m", "src.cli", *args]


def _module(module: str, *args: str) -> list[str]:
    return [sys.executable, "-m", module, *args]


def plan(*, apply: bool, start: date, end: date) -> list[Stage]:
    if not apply:
        return [
            Stage("source-registry", "inventory", _module("src.orchestration.source_runtime", "reference-check")),
            Stage("global-dam-watch", "confirmed-blocker", [], required=False,
                  status="SKIPPED", blocker="Interactive Google Form; no direct dataset URL"),
            Stage("nisvr", "excluded", [], required=False, status="SKIPPED",
                  blocker="EXCLUDED_FROM_AUTOMATED_INGESTION"),
        ]

    window = (start.isoformat(), end.isoformat())
    stages = [
        Stage("kazhydromet", "acquire-current", _cli(
            "harvest-kazhydromet-water", "--product", "all", "--region", "all",
            "--start-date", window[0], "--end-date", window[1], "--limit", "100",
        )),
        Stage("kazhydromet", "finalize-current", _module(
            "src.orchestration.source_runtime", "finalize-kazhydromet",
            "--from-date", window[0], "--to-date", window[1],
        )),
        Stage("kegoc", "publish-national-hpp-generation", _module(
            "src.orchestration.source_runtime", "kegoc-generation",
        )),
        Stage("data-egov", "acquire", _cli("harvest-data-egov-water")),
        Stage("data-egov", "publish", _cli("load-data-egov-water")),
        Stage("samruk-energy", "discover", _cli(
            "harvest-web", "samruk-energy-hydro", "--max-depth", "1",
            "--max-pages", "8", "--max-resources", "30",
            "--start-date", "2024-01-01", "--end-date", window[1],
            "--kind", "page_snapshot", "--kind", "file",
        ), required=False),
        Stage("korem", "discover", _cli(
            "harvest-web", "korem-hydro-auctions", "--max-depth", "1",
            "--max-pages", "8", "--max-resources", "30",
            "--start-date", "2024-01-01", "--end-date", window[1],
            "--kind", "page_snapshot", "--kind", "file",
        ), required=False),
        Stage("samruk-energy+korem", "publish", _module(
            "src.orchestration.source_runtime", "public-facts",
        )),
        Stage("geonames", "acquire-and-project", _module(
            "src.hydrography.geonames_kazakhstan", "--apply",
        )),
        Stage("hydrolakes", "acquire-and-subset", _module(
            "src.hydrography.hydrolakes", "--apply",
        )),
        Stage("hydrorivers+hydrobasins+hydrolakes", "reference-subsets", _module(
            "src.orchestration.source_runtime", "reference-check",
        )),
        Stage("openstreetmap", "replay-bounded-snapshot", _module(
            "src.orchestration.source_runtime", "osm-replay",
        )),
        Stage("copernicus", "eo-ready", _module(
            "src.orchestration.source_runtime", "eo-check",
        )),
        Stage("kz-renewable-registry-hydro", "local-export", [], required=False,
              status="SKIPPED", blocker="LOCAL_EXPORT_REQUIRED"),
        Stage("global-dam-watch", "confirmed-blocker", [], required=False,
              status="SKIPPED", blocker="Interactive Google Form; no direct dataset URL"),
        Stage("nisvr", "excluded", [], required=False, status="SKIPPED",
              blocker="EXCLUDED_FROM_AUTOMATED_INGESTION"),
    ]
    return stages


def run(
    *, apply: bool, days: int | None = None,
    from_date: date | None = None, to_date: date | None = None,
) -> dict:
    end = to_date or date.today()
    if from_date is not None:
        start = from_date
    elif days is not None:
        start = end - timedelta(days=max(days - 1, 0))
    else:
        # The application/research contract is explicitly 2024+.  A normal
        # production run must therefore revisit that entire window; source
        # checksum and canonical keys keep the operation idempotent.
        start = date(2024, 1, 1)
    if start > end:
        raise ValueError("from_date must not be after to_date")
    stages = plan(apply=apply, start=start, end=end)
    for stage in stages:
        if stage.status == "SKIPPED":
            continue
        started = time.perf_counter()
        completed = subprocess.run(stage.command, check=False)
        stage.duration_seconds = round(time.perf_counter() - started, 3)
        stage.return_code = completed.returncode
        stage.status = "SUCCESS" if completed.returncode == 0 else "FAILED"
    payload = {
        "apply": apply,
        "from_date": start.isoformat(),
        "to_date": end.isoformat(),
        "stages": [asdict(stage) for stage in stages],
    }
    root = Path("storage/orchestration/registry_ingest")
    root.mkdir(parents=True, exist_ok=True)
    (root / "latest.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    payload["failed_required"] = sum(
        stage.status == "FAILED" and stage.required for stage in stages
    )
    payload["warnings"] = sum(
        stage.status == "FAILED" and not stage.required for stage in stages
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--days", type=int)
    parser.add_argument("--from-date", type=date.fromisoformat)
    parser.add_argument("--to-date", type=date.fromisoformat)
    args = parser.parse_args()
    result = run(
        apply=args.apply, days=args.days,
        from_date=args.from_date, to_date=args.to_date,
    )
    return 1 if result["failed_required"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
