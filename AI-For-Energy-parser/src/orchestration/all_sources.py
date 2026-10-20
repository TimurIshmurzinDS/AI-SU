from __future__ import annotations

import json
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable

from src.sources.temporal_window import clamp_to_current_window


WEB_ENTITY_SOURCES = (
    "kegoc",
    "gem-hydropower",
    "iha-outlook-2025",
)

SOURCE_PLAN = (
    "kegoc",
    "gem-hydropower",
    "iha-outlook-2025",
    "gem-wiki",
    "kazhydromet",
    "kazhydromet-water",
    "data-egov-water",
    "kz-renewable-registry-hydro",
    "geonames-kazakhstan-hydro",
    "hydrolakes-kazakhstan",
    "openstreetmap-kazakhstan-hydro",
    "copernicus-kazakhstan",
    "ili-balkhash-curated-topology",
)


@dataclass
class AllSourcesStage:
    name: str
    command: list[str]
    source: str = "platform"
    required: bool = True
    status: str = "PENDING"
    return_code: int | None = None
    duration_seconds: float = 0.0
    error: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class AllSourcesResult:
    from_date: str
    to_date: str
    apply: bool
    sources: list[str] = field(default_factory=lambda: list(SOURCE_PLAN))
    stages: list[AllSourcesStage] = field(default_factory=list)
    success: int = 0
    failed: int = 0
    skipped: int = 0
    warnings: int = 0
    report_path: str | None = None


def _parse_date(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()


def _temporal_window(start: date, end: date) -> tuple[date, date]:
    return clamp_to_current_window(start, end)


def _report_path() -> Path:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    return Path("storage/orchestration/all_sources") / f"all_sources_{stamp}.json"


def _announce(stage: AllSourcesStage) -> None:
    print()
    print("=" * 100)
    print(f"[V14.5E] STAGE: {stage.name}")
    print(f"source={stage.source}; required={stage.required}")
    print("[CMD] " + " ".join(stage.command))
    print("=" * 100)


def _attach_historical_quality(stage: AllSourcesStage) -> None:
    if stage.name != "kazhydromet-historical":
        return
    path = Path("storage/backfill/runs/latest.json")
    if not path.exists():
        return
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        stages = {item.get("name"): item for item in payload.get("stages", [])}
        candidate = stages.get("build-candidates-selected-assets", {}).get("details", {})
        validation = stages.get("validate-selected-assets", {}).get("details", {})
        canonical = stages.get("canonical-selected-assets", {}).get("details", {})
        dwh = stages.get("dwh-selected-assets", {}).get("details", {})
        acquisition = stages.get("historical-backfill", {}).get("details", {})

        cand_totals = candidate.get("totals", {})
        val_totals = validation.get("totals", {})
        can_totals = canonical.get("totals", {})
        dwh_totals = dwh.get("totals", {})

        stage.details["quality"] = {
            "selected_assets": acquisition.get("selected", len(payload.get("selected_assets", []))),
            "candidate_facts": cand_totals.get("facts", 0),
            "validated": val_totals.get("decisions", {}).get("VALIDATED", 0),
            "review": val_totals.get("decisions", {}).get("REVIEW", 0),
            "rejected": val_totals.get("decisions", {}).get("REJECTED", 0),
            "canonical_facts": can_totals.get("facts", 0),
            "dwh_loaded_facts": dwh_totals.get("loaded_facts", 0),
            "dwh_provenance": dwh_totals.get("loaded_provenance", 0),
        }
    except Exception as exc:
        stage.details["quality_report_warning"] = f"{type(exc).__name__}: {exc}"


def _execute(stage: AllSourcesStage) -> AllSourcesStage:
    _announce(stage)
    started = time.perf_counter()
    try:
        completed = subprocess.run(stage.command, check=False)
        stage.return_code = completed.returncode
        if completed.returncode == 0:
            stage.status = "SUCCESS"
        else:
            stage.status = "FAILED"
            stage.error = f"exit_code={completed.returncode}"
        _attach_historical_quality(stage)
    except KeyboardInterrupt:
        stage.return_code = 130
        stage.status = "FAILED"
        stage.error = "Interrupted"
        raise
    except Exception as exc:
        stage.return_code = 1
        stage.status = "FAILED"
        stage.error = f"{type(exc).__name__}: {exc}"
    finally:
        stage.duration_seconds = round(time.perf_counter() - started, 3)
    return stage


def build_plan(
    *,
    from_date: str,
    to_date: str,
    apply: bool,
    max_historical_items: int | None = None,
    dpi: int = 300,
    include_gem_wiki: bool = True,
    run_ocr: bool = True,
) -> list[AllSourcesStage]:
    start, end = _temporal_window(_parse_date(from_date), _parse_date(to_date))
    if end < start:
        raise ValueError("to-date must be >= from-date")
    if dpi < 72:
        raise ValueError("dpi must be >= 72")
    if max_historical_items is not None and max_historical_items < 1:
        raise ValueError("max-historical-items must be >= 1")

    py = sys.executable
    stages: list[AllSourcesStage] = []

    web_cmd = [py, "-m", "src.cli", "run-full"]
    if apply:
        web_cmd.append("--apply")
    stages.append(
        AllSourcesStage(
            name="web-current-all",
            command=web_cmd,
            source="kegoc+gem-hydropower+iha-outlook-2025",
        )
    )

    for source in WEB_ENTITY_SOURCES:
        cmd = [py, "-m", "src.cli", "web-entities-resolve", source]
        if apply:
            cmd.append("--apply")
        stages.append(
            AllSourcesStage(
                name=f"web-entities-{source}",
                command=cmd,
                source=source,
            )
        )

    # GEM Wiki currently has no canonical/DWH semantic adapter. We still ingest
    # its public pages/resources into the Data Lake on APPLY. Failure is isolated.
    if include_gem_wiki:
        if apply:
            stages.append(
                AllSourcesStage(
                    name="gem-wiki-datalake",
                    command=[
                        py,
                        "-m",
                        "src.cli",
                        "harvest-web",
                        "gem-wiki",
                        "--max-depth",
                        "1",
                        "--max-pages",
                        "30",
                        "--max-resources",
                        "50",
                        "--relevance-term",
                        "Kazakhstan",
                        "--relevance-term",
                        "Kazakh",
                        "--relevance-term",
                        "hydroelectric",
                        "--relevance-term",
                        "hydropower",
                        "--relevance-term",
                        "reservoir",
                        "--relevance-term",
                        "dam",
                        "--min-selected",
                        "1",
                        "--fail-on-partial",
                    ],
                    source="gem-wiki",
                    required=False,
                )
            )
        else:
            stages.append(
                AllSourcesStage(
                    name="gem-wiki-datalake",
                    command=[],
                    source="gem-wiki",
                    required=False,
                    status="SKIPPED",
                    error="harvest-web has no dry-run mode; skipped in DRY_RUN",
                )
            )

    historical_cmd = [
        py,
        "-m",
        "src.cli",
        "backfill-full",
        "--source",
        "kazhydromet",
        "--from-date",
        start.isoformat(),
        "--to-date",
        end.isoformat(),
        "--dpi",
        str(dpi),
        "--no-graph",
        "--no-check",
    ]
    if max_historical_items is not None:
        historical_cmd += ["--max-items", str(max_historical_items)]
    if not run_ocr:
        historical_cmd.append("--no-ocr")
    if apply:
        historical_cmd.append("--apply")

    stages.append(
        AllSourcesStage(
            name="kazhydromet-historical",
            command=historical_cmd,
            source="kazhydromet",
        )
    )

    water_command = [
        py,
        "-m",
        "src.cli",
        "harvest-kazhydromet-water" if apply else "discover-kazhydromet-water",
        "--product",
        "all",
        "--region",
        "all",
        "--start-date",
        start.isoformat(),
        "--end-date",
        end.isoformat(),
        "--limit",
        "500",
    ]
    stages.append(
        AllSourcesStage(
            name="kazhydromet-water-resources",
            command=water_command,
            source="kazhydromet-water",
            required=False,
        )
    )

    national_command = [
        py,
        "-m",
        "src.orchestration.registry_ingest",
        "--from-date",
        start.isoformat(),
        "--to-date",
        end.isoformat(),
    ]
    if apply:
        national_command.append("--apply")
    stages.append(
        AllSourcesStage(
            name="kazakhstan-water-national",
            command=national_command,
            source="national-water-registry",
        )
    )

    geonames_command = [py, "-m", "src.hydrography.geonames_kazakhstan"]
    ili_command = [py, "-m", "src.hydrography.ili_balkhash"]
    if apply:
        geonames_command.append("--apply")
        ili_command.append("--apply")
    stages.extend(
        [
            AllSourcesStage(
                name="kazakhstan-hydro-gazetteer",
                command=geonames_command,
                source="geonames-kazakhstan-hydro",
            ),
            AllSourcesStage(
                name="ili-balkhash-topology",
                command=ili_command,
                source="ili-balkhash-curated-topology",
                required=False,
            ),
        ]
    )

    if apply:
        stages.extend(
            [
                AllSourcesStage(
                    name="graph-build-global",
                    command=[py, "-m", "src.cli", "graph-build"],
                ),
                AllSourcesStage(
                    name="graph-load-global",
                    command=[py, "-m", "src.cli", "graph-load"],
                ),
                AllSourcesStage(
                    name="production-check",
                    command=[py, "-m", "src.cli", "production-check", "--strict"],
                ),
            ]
        )

    return stages


def run_all_sources(
    *,
    from_date: str,
    to_date: str,
    apply: bool = False,
    max_historical_items: int | None = None,
    dpi: int = 300,
    include_gem_wiki: bool = True,
    run_ocr: bool = True,
    executor: Callable[[AllSourcesStage], AllSourcesStage] | None = None,
) -> AllSourcesResult:
    start, end = _temporal_window(_parse_date(from_date), _parse_date(to_date))
    if end < start:
        raise ValueError("to-date must be >= from-date")

    result = AllSourcesResult(
        from_date=start.isoformat(),
        to_date=end.isoformat(),
        apply=apply,
    )
    stages = build_plan(
        from_date=start.isoformat(),
        to_date=end.isoformat(),
        apply=apply,
        max_historical_items=max_historical_items,
        dpi=dpi,
        include_gem_wiki=include_gem_wiki,
        run_ocr=run_ocr,
    )
    runner = executor or _execute
    hard_failure = False

    for stage in stages:
        if stage.status == "SKIPPED":
            result.stages.append(stage)
            continue

        if hard_failure and stage.name in {
            "graph-build-global",
            "graph-load-global",
            "production-check",
        }:
            stage.status = "SKIPPED"
            stage.error = "Skipped publication because an upstream required stage failed"
            result.stages.append(stage)
            continue

        finished = runner(stage)
        result.stages.append(finished)

        if finished.status == "FAILED" and finished.required:
            hard_failure = True

    result.success = sum(s.status == "SUCCESS" for s in result.stages)
    result.failed = sum(s.status == "FAILED" and s.required for s in result.stages)
    result.warnings = sum(s.status == "FAILED" and not s.required for s in result.stages)
    result.skipped = sum(s.status == "SKIPPED" for s in result.stages)
    _save_report(result)
    return result


def _save_report(result: AllSourcesResult) -> None:
    path = _report_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    result.report_path = str(path)
    payload = asdict(result)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    latest = path.parent / "latest.json"
    latest.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
