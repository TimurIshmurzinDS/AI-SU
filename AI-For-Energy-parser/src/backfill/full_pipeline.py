from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable

from src.backfill.service import BackfillAsset, run_backfill
from src.backfill.state import BackfillStateStore
from src.sources.temporal_window import clamp_to_current_window


@dataclass
class FullBackfillStage:
    name: str
    command: list[str] = field(default_factory=list)
    status: str = "PENDING"
    return_code: int | None = None
    duration_seconds: float = 0.0
    error: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class FullBackfillResult:
    source: str
    from_date: str
    to_date: str
    apply: bool
    dpi: int
    stages: list[FullBackfillStage] = field(default_factory=list)
    selected_assets: list[str] = field(default_factory=list)
    success: int = 0
    failed: int = 0
    skipped: int = 0
    report_path: str | None = None


def _parse_date(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()


def _report_path() -> Path:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    return Path("storage/backfill/runs") / f"backfill_full_{stamp}.json"


def _announce(name: str, detail: str | None = None) -> None:
    print()
    print("=" * 100)
    print(f"[V14.5D] STAGE: {name}")
    if detail:
        print(detail)
    print("=" * 100)


def _finish_stage(
    stage: FullBackfillStage,
    started: float,
    *,
    processed: int = 0,
    skipped: int = 0,
    failed: int = 0,
    extra: dict | None = None,
) -> FullBackfillStage:
    stage.duration_seconds = round(time.perf_counter() - started, 3)
    stage.details = {
        "processed": processed,
        "skipped": skipped,
        "failed": failed,
        **(extra or {}),
    }
    if failed and processed:
        stage.status = "PARTIAL"
        stage.error = f"{failed} item(s) failed"
    elif failed:
        stage.status = "FAILED"
        stage.error = f"{failed} item(s) failed"
    elif processed == 0 and skipped > 0:
        stage.status = "SKIPPED"
    else:
        stage.status = "SUCCESS"
    return stage


def _record_exception(stage: FullBackfillStage, started: float, exc: Exception) -> None:
    stage.status = "FAILED"
    stage.return_code = 1
    stage.error = f"{type(exc).__name__}: {exc}"
    stage.duration_seconds = round(time.perf_counter() - started, 3)


def _asset_ids(items: list[BackfillAsset]) -> list[str]:
    return [
        item.generic_asset_id
        for item in items
        if item.generic_asset_id
    ]


def _merge_numeric_stats(target: dict[str, Any], value: dict[str, Any]) -> None:
    """Recursively sum numeric action metadata for batch quality reporting."""
    for key, item in value.items():
        if isinstance(item, bool):
            continue
        if isinstance(item, (int, float)):
            target[key] = target.get(key, 0) + item
        elif isinstance(item, dict):
            child = target.setdefault(key, {})
            if isinstance(child, dict):
                _merge_numeric_stats(child, item)


def _run_asset_phase(
    *,
    name: str,
    items: list[BackfillAsset],
    checkpoint: str,
    state: BackfillStateStore,
    blocked: set[str],
    action: Callable[[BackfillAsset, str], dict | None],
) -> FullBackfillStage:
    stage = FullBackfillStage(name=name)
    _announce(name, f"selected={len(items)}; asset-scoped=True")
    started = time.perf_counter()
    processed = skipped = failed = 0
    errors: dict[str, str] = {}
    totals: dict[str, Any] = {}

    for item in items:
        asset_id = item.generic_asset_id
        if not asset_id:
            failed += 1
            errors[item.url] = "Missing generic_asset_id"
            continue

        if asset_id in blocked:
            skipped += 1
            continue

        if state.checkpoint_done(item, checkpoint):
            skipped += 1
            continue

        try:
            metadata = action(item, asset_id) or {}
            _merge_numeric_stats(totals, metadata)
            state.mark(item, checkpoint, "DONE", metadata=metadata)
            processed += 1
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            state.mark(item, checkpoint, "FAILED", error=message)
            blocked.add(asset_id)
            errors[asset_id] = message
            failed += 1

    return _finish_stage(
        stage,
        started,
        processed=processed,
        skipped=skipped,
        failed=failed,
        extra={"errors": errors, "totals": totals},
    )


def run_full_backfill(
    *,
    source: str,
    from_date: str,
    to_date: str,
    apply: bool = False,
    max_items: int | None = None,
    dpi: int = 300,
    run_ocr: bool = True,
    run_graph: bool = True,
    strict_check: bool = True,
) -> FullBackfillResult:
    """
    V14.5D asset-scoped historical pipeline.

    `max_items` is applied once by discovery and the exact returned assets are
    used for every downstream asset phase. Source-wide OCR/candidate/validation/
    canonical/DWH commands are intentionally not used here.
    """
    start = _parse_date(from_date)
    end = _parse_date(to_date)
    start, end = clamp_to_current_window(start, end)
    if end < start:
        raise ValueError("to-date must be >= from-date")
    if dpi < 72:
        raise ValueError("dpi must be >= 72")

    result = FullBackfillResult(
        source=source,
        from_date=start.isoformat(),
        to_date=end.isoformat(),
        apply=apply,
        dpi=dpi,
    )
    state = BackfillStateStore()
    blocked: set[str] = set()

    # ------------------------------------------------------------------
    # 1. Discovery / immutable Bronze / physical parse.
    # ------------------------------------------------------------------
    acquisition = FullBackfillStage(name="historical-backfill")
    _announce(
        "historical-backfill",
        f"source={source}; range={start.isoformat()}..{end.isoformat()}; max_items={max_items}",
    )
    started = time.perf_counter()
    try:
        backfill_result = run_backfill(
            source=source,
            from_date=start.isoformat(),
            to_date=end.isoformat(),
            apply=apply,
            max_items=max_items,
        )
        acquisition.duration_seconds = round(time.perf_counter() - started, 3)
        acquisition.status = "FAILED" if backfill_result.failed else "SUCCESS"
        acquisition.error = (
            f"{backfill_result.failed} acquisition item(s) failed"
            if backfill_result.failed
            else None
        )
        acquisition.details = {
            "discovered": backfill_result.discovered,
            "selected": backfill_result.selected,
            "already_known": backfill_result.already_known,
            "downloaded": backfill_result.downloaded,
            "reused_content": backfill_result.reused_content,
            "ingested": backfill_result.ingested,
            "parsed": backfill_result.parsed,
            "failed": backfill_result.failed,
        }
        print(
            f"[V14.5D] discovered={backfill_result.discovered} "
            f"selected={backfill_result.selected} "
            f"already_known={backfill_result.already_known} "
            f"failed={backfill_result.failed}"
        )
    except Exception as exc:
        _record_exception(acquisition, started, exc)
        result.stages.append(acquisition)
        _save_report(result)
        return result

    result.stages.append(acquisition)
    selected = list(backfill_result.items)
    result.selected_assets = _asset_ids(selected)

    if not apply:
        _save_report(result)
        _finalize_result(result)
        return result

    # Backward-compatible migration: ALREADY_KNOWN means acquisition can be
    # reused, not that the full semantic pipeline is complete.
    for item in selected:
        if item.generic_asset_id:
            state.mark(
                item,
                "parsed",
                "DONE",
                metadata={"acquisition_status": item.status},
            )
        else:
            blocked.add(item.url)

    # ------------------------------------------------------------------
    # 2. OCR decision and per-asset OCR only when required.
    # ------------------------------------------------------------------
    from src.ocr.doctor import doctor as ocr_doctor
    from src.ocr.models import OCRConfig
    from src.ocr.service import OCRService

    ocr_service = OCRService()
    ocr_decisions: dict[str, tuple[bool, str, dict]] = {}
    for item in selected:
        asset_id = item.generic_asset_id
        if not asset_id or asset_id in blocked:
            continue
        try:
            ocr_decisions[asset_id] = ocr_service.needs_ocr(asset_id)
        except Exception as exc:
            blocked.add(asset_id)
            state.mark(
                item,
                "ocr",
                "FAILED",
                error=f"{type(exc).__name__}: {exc}",
            )

    needs_any_ocr = any(value[0] for value in ocr_decisions.values())
    doctor_stage = FullBackfillStage(name="ocr-doctor")
    _announce("ocr-doctor", f"selected_assets={len(selected)}; needs_ocr={needs_any_ocr}")
    doctor_started = time.perf_counter()
    doctor_ready = True

    if run_ocr and needs_any_ocr:
        status = ocr_doctor(OCRConfig(languages=["kaz", "rus", "eng"], dpi=dpi))
        doctor_ready = bool(status.ready)
        doctor_stage.duration_seconds = round(time.perf_counter() - doctor_started, 3)
        doctor_stage.status = "SUCCESS" if doctor_ready else "FAILED"
        doctor_stage.error = None if doctor_ready else "; ".join(status.warnings)
        doctor_stage.details = {
            "requested": status.requested_languages,
            "selected": status.selected_languages,
            "missing": status.missing_languages,
        }
    else:
        doctor_stage.duration_seconds = round(time.perf_counter() - doctor_started, 3)
        doctor_stage.status = "SKIPPED"
        doctor_stage.details = {
            "reason": "OCR disabled or no selected asset requires OCR"
        }

    result.stages.append(doctor_stage)

    ocr_stage = FullBackfillStage(name="ocr-selected-assets")
    _announce("ocr-selected-assets", "Only selected assets can be OCRed; source-wide OCR is disabled here.")
    ocr_started = time.perf_counter()
    ocr_processed = ocr_skipped = ocr_failed = 0
    ocr_errors: dict[str, str] = {}

    for item in selected:
        asset_id = item.generic_asset_id
        if not asset_id or asset_id in blocked:
            ocr_skipped += 1
            continue

        if state.checkpoint_done(item, "ocr"):
            ocr_skipped += 1
            continue

        needed, reason, evidence_stats = ocr_decisions.get(
            asset_id,
            (False, "decision_unavailable", {}),
        )

        if not needed:
            state.mark(
                item,
                "ocr",
                "SKIPPED",
                metadata={
                    "reason": reason,
                    "evidence": evidence_stats,
                },
            )
            ocr_skipped += 1
            continue

        if not run_ocr:
            state.mark(
                item,
                "ocr",
                "DEFERRED",
                metadata={"reason": "OCR required but disabled by --no-ocr"},
            )
            ocr_skipped += 1
            continue

        if not doctor_ready:
            message = doctor_stage.error or "OCR doctor is not ready"
            state.mark(item, "ocr", "FAILED", error=message)
            blocked.add(asset_id)
            ocr_errors[asset_id] = message
            ocr_failed += 1
            continue

        try:
            generated, manifest = ocr_service.process_asset(asset_id, dpi=dpi)
            state.mark(
                item,
                "ocr",
                "DONE",
                metadata={
                    "reason": reason,
                    "ocr_units": len(generated),
                    "pages": len(manifest.get("page_stats", [])),
                    "languages": manifest.get("languages", []),
                },
            )
            ocr_processed += 1
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            state.mark(item, "ocr", "FAILED", error=message)
            blocked.add(asset_id)
            ocr_errors[asset_id] = message
            ocr_failed += 1

    result.stages.append(
        _finish_stage(
            ocr_stage,
            ocr_started,
            processed=ocr_processed,
            skipped=ocr_skipped,
            failed=ocr_failed,
            extra={"errors": ocr_errors},
        )
    )

    # ------------------------------------------------------------------
    # 3. Candidate -> validation -> canonical -> DWH, exact selected assets.
    # ------------------------------------------------------------------
    from src.canonical.service import CanonicalizationService
    from src.dwh.service import DWHService
    from src.facts.service import CandidateFactService
    from src.validation.service import ValidationService

    candidate_service = CandidateFactService()
    validation_service = ValidationService()
    canonical_service = CanonicalizationService()
    dwh_service = DWHService()

    result.stages.append(
        _run_asset_phase(
            name="build-candidates-selected-assets",
            items=selected,
            checkpoint="candidates",
            state=state,
            blocked=blocked,
            action=lambda item, asset_id: {
                "facts": len(candidate_service.build_asset(asset_id)[0])
            },
        )
    )

    def _validate(item: BackfillAsset, asset_id: str) -> dict:
        items, _outputs, stats = validation_service.validate_asset(asset_id)
        return {
            "total": len(items),
            "decisions": stats.get("decisions", {}),
            "issue_codes": stats.get("issue_codes", {}),
        }

    result.stages.append(
        _run_asset_phase(
            name="validate-selected-assets",
            items=selected,
            checkpoint="validation",
            state=state,
            blocked=blocked,
            action=_validate,
        )
    )

    def _canonical(item: BackfillAsset, asset_id: str) -> dict:
        facts, _outputs, stats = canonical_service.build_asset(asset_id)
        return {
            "facts": len(facts),
            "created_entities": stats.get("created_entities", 0),
            "reused_entities": stats.get("reused_entities", 0),
        }

    result.stages.append(
        _run_asset_phase(
            name="canonical-selected-assets",
            items=selected,
            checkpoint="canonical",
            state=state,
            blocked=blocked,
            action=_canonical,
        )
    )

    def _dwh(item: BackfillAsset, asset_id: str) -> dict:
        loaded = dwh_service.load_asset(asset_id)
        return {
            "status": loaded.status,
            "canonical_facts": loaded.canonical_facts,
            "loaded_facts": loaded.loaded_facts,
            "loaded_entities": loaded.loaded_entities,
            "loaded_provenance": loaded.loaded_provenance,
            "message": loaded.message,
        }

    result.stages.append(
        _run_asset_phase(
            name="dwh-selected-assets",
            items=selected,
            checkpoint="dwh",
            state=state,
            blocked=blocked,
            action=_dwh,
        )
    )

    eligible = [
        item
        for item in selected
        if item.generic_asset_id and item.generic_asset_id not in blocked
    ]

    # ------------------------------------------------------------------
    # 4. Batch semantic / Graph projection. These layers are global stores and
    # are idempotent, so one projection after the selected batch is intentional.
    # ------------------------------------------------------------------
    semantic_ok = True
    semantic_stage = FullBackfillStage(name="build-semantic-batch")
    _announce("build-semantic-batch", f"eligible_assets={len(eligible)}")
    semantic_started = time.perf_counter()
    try:
        if eligible:
            from src.semantics.service import SemanticService

            stats = SemanticService().build_source(source)
            semantic_stage.status = "SUCCESS"
            semantic_stage.details = dict(stats or {})
            for item in eligible:
                state.mark(item, "semantic", "DONE", metadata=semantic_stage.details)
        else:
            semantic_stage.status = "SKIPPED"
            semantic_stage.details = {"reason": "No eligible selected assets"}
    except Exception as exc:
        semantic_ok = False
        _record_exception(semantic_stage, semantic_started, exc)
        for item in eligible:
            state.mark(item, "semantic", "FAILED", error=semantic_stage.error)
    semantic_stage.duration_seconds = round(time.perf_counter() - semantic_started, 3)
    result.stages.append(semantic_stage)

    graph_ok = True
    if run_graph and semantic_ok and eligible:
        from src.graph.service import GraphService

        graph_service = GraphService()

        _announce("graph-build", "Global semantic projection after selected asset batch.")
        build_stage = FullBackfillStage(name="graph-build")
        graph_build_started = time.perf_counter()
        try:
            projection = graph_service.build()
            build_stage.status = "SUCCESS"
            build_stage.details = {
                "entities": projection.entities,
                "relations": projection.relations,
                "assertions": projection.assertions,
                "semantic_triples": projection.semantic_triples,
                "provenance_triples": projection.provenance_triples,
            }
        except Exception as exc:
            graph_ok = False
            _record_exception(build_stage, graph_build_started, exc)
        build_stage.duration_seconds = round(time.perf_counter() - graph_build_started, 3)
        result.stages.append(build_stage)

        _announce("graph-load")
        load_stage = FullBackfillStage(name="graph-load")
        graph_load_started = time.perf_counter()
        if graph_ok:
            try:
                graph_payload = graph_service.load()
                load_stage.status = "SUCCESS"
                load_stage.details = {
                    key: value
                    for key, value in graph_payload.items()
                    if key not in {"semantic_load", "provenance_load"}
                }
                for item in eligible:
                    state.mark(item, "graph", "DONE", metadata=load_stage.details)
            except Exception as exc:
                graph_ok = False
                _record_exception(load_stage, graph_load_started, exc)
                for item in eligible:
                    state.mark(item, "graph", "FAILED", error=load_stage.error)
        else:
            load_stage.status = "SKIPPED"
            load_stage.details = {"reason": "graph-build failed"}
        load_stage.duration_seconds = round(time.perf_counter() - graph_load_started, 3)
        result.stages.append(load_stage)
    else:
        graph_ok = not run_graph or semantic_ok
        for name in ["graph-build", "graph-load"]:
            stage = FullBackfillStage(name=name, status="SKIPPED")
            stage.details = {
                "reason": (
                    "Graph disabled"
                    if not run_graph
                    else "Semantic stage failed or no eligible assets"
                )
            }
            result.stages.append(stage)
        if not run_graph:
            for item in eligible:
                state.mark(item, "graph", "SKIPPED", metadata={"reason": "Graph disabled"})

    # ------------------------------------------------------------------
    # 5. Integrity check.
    # ------------------------------------------------------------------
    check_ok = True
    check_stage = FullBackfillStage(name="production-check")
    _announce("production-check", f"strict={strict_check}")
    check_started = time.perf_counter()
    if strict_check:
        try:
            from src.production.acceptance import run_acceptance, result_to_dict

            acceptance = run_acceptance()
            payload = result_to_dict(acceptance)
            check_stage.details = payload
            check_ok = acceptance.healthy
            check_stage.status = "SUCCESS" if check_ok else "FAILED"
            if not check_ok:
                check_stage.error = f"{acceptance.failed} acceptance check(s) failed"
        except Exception as exc:
            check_ok = False
            _record_exception(check_stage, check_started, exc)
    else:
        check_stage.status = "SKIPPED"
        check_stage.details = {"reason": "Strict check disabled"}
    check_stage.duration_seconds = round(time.perf_counter() - check_started, 3)
    result.stages.append(check_stage)

    # Only now is a selected asset complete from the backfill orchestrator's
    # perspective. A zero-fact canonical asset may still be COMPLETE: validation
    # deliberately chose not to promote uncertain data.
    if semantic_ok and graph_ok and check_ok:
        for item in eligible:
            state.mark(item, "complete", "DONE")

    _finalize_result(result)
    _save_report(result)
    return result


def _finalize_result(result: FullBackfillResult) -> None:
    result.success = sum(stage.status == "SUCCESS" for stage in result.stages)
    result.failed = sum(stage.status in {"FAILED", "PARTIAL"} for stage in result.stages)
    result.skipped = sum(stage.status == "SKIPPED" for stage in result.stages)


def _save_report(result: FullBackfillResult) -> None:
    _finalize_result(result)
    path = _report_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    result.report_path = str(path)
    payload = asdict(result)
    payload["created_at"] = datetime.now().isoformat()
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    latest = path.parent / "latest.json"
    latest.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
