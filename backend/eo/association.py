"""Deterministic temporal matching and exploratory association, never causality."""
from __future__ import annotations

import hashlib
from datetime import date, datetime, timezone

import numpy as np

from .models import ScientificAnalysisResult, TemporalAlignmentRecord

MIN_ASSOCIATION_PAIRS = 5


def _parse_time(value: str) -> datetime | date:
    text = str(value)
    if len(text) == 10:
        return date.fromisoformat(text)
    parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("TIMEZONE_REQUIRED")
    return parsed.astimezone(timezone.utc)


def align_times(eo_datetime: str, observation_datetime: str, *, tolerance_hours: float = 48) -> TemporalAlignmentRecord:
    if not 0 < tolerance_hours <= 168:
        raise ValueError("INVALID_TEMPORAL_TOLERANCE")
    eo = _parse_time(eo_datetime)
    observation = _parse_time(observation_datetime)
    if isinstance(eo, datetime) and isinstance(observation, datetime):
        delta_hours = abs((observation - eo).total_seconds()) / 3600
        return TemporalAlignmentRecord(eo_datetime, observation_datetime,
                                       delta_hours, delta_hours / 24, "UTC_nearest_timestamp",
                                       tolerance_hours, "MATCH" if delta_hours <= tolerance_hours else "OUT_OF_WINDOW")
    eo_date = eo.date() if isinstance(eo, datetime) else eo
    obs_date = observation.date() if isinstance(observation, datetime) else observation
    delta_days = float(abs((obs_date - eo_date).days))
    tolerance_days = int(tolerance_hours // 24)
    return TemporalAlignmentRecord(eo_datetime, observation_datetime,
                                   None, delta_days, "calendar_date_only_no_hour_claim",
                                   tolerance_hours,
                                   "DATE_MATCH_TIME_UNKNOWN" if delta_days <= tolerance_days else "OUT_OF_WINDOW",
                                   float(tolerance_days))


def pair_observations(eo_rows: list[dict], dwh_rows: list[dict], *,
                      tolerance_hours: float = 48) -> tuple[list[dict], list[TemporalAlignmentRecord]]:
    pairs: list[dict] = []
    alignments: list[TemporalAlignmentRecord] = []
    used_dwh: set[str] = set()
    for eo in sorted(eo_rows, key=lambda row: row["datetime"]):
        candidates = []
        for dwh in dwh_rows:
            row_id = str(dwh["evidence_id"])
            if row_id in used_dwh or dwh.get("value") is None:
                continue
            record = align_times(eo["datetime"], dwh["datetime"], tolerance_hours=tolerance_hours)
            if record.match_status in {"MATCH", "DATE_MATCH_TIME_UNKNOWN"}:
                candidates.append((record.delta_hours if record.delta_hours is not None else record.delta_days * 24,
                                   row_id, dwh, record))
        if not candidates:
            continue
        _, row_id, dwh, record = min(candidates, key=lambda item: (item[0], item[1]))
        used_dwh.add(row_id)
        pairs.append({"eo_evidence_id": eo["evidence_id"], "dwh_evidence_id": row_id,
                      "eo_datetime": eo["datetime"], "observation_datetime": dwh["datetime"],
                      "area_m2": float(eo["area_m2"]), "value": float(dwh["value"]),
                      "unit": dwh.get("unit"), "station_entity_id": dwh.get("station_entity_id")})
        alignments.append(record)
    return pairs, alignments


def _average_ranks(values: np.ndarray) -> np.ndarray:
    order = np.argsort(values, kind="stable")
    ranks = np.empty(len(values), dtype=float)
    i = 0
    while i < len(values):
        j = i + 1
        while j < len(values) and values[order[j]] == values[order[i]]:
            j += 1
        ranks[order[i:j]] = (i + j - 1) / 2 + 1
        i = j
    return ranks


def association_result(pairs: list[dict], *, reservoir_entity_id: str,
                       station_entity_id: str, relation_status: str,
                       tolerance_hours: float = 48) -> ScientificAnalysisResult:
    unique = {(p["eo_evidence_id"], p["dwh_evidence_id"]) for p in pairs}
    if len(unique) != len(pairs) or len({p["eo_evidence_id"] for p in pairs}) != len(pairs):
        raise ValueError("DUPLICATE_PAIR")
    if len({p["eo_datetime"][:10] for p in pairs}) != len(pairs):
        raise ValueError("DUPLICATE_EO_ACQUISITION_DATE")
    if any(p.get("station_entity_id") != station_entity_id for p in pairs):
        raise ValueError("CANONICAL_STATION_MISMATCH")
    units = {p.get("unit") for p in pairs}
    if len(units) > 1 or None in units:
        raise ValueError("INCOMPATIBLE_OR_MISSING_UNITS")
    dates = sorted(p["eo_datetime"] for p in pairs)
    identity = "|".join(sorted(f"{p['eo_evidence_id']}:{p['dwh_evidence_id']}" for p in pairs))
    result_id = "eo-assoc-" + hashlib.sha256(identity.encode()).hexdigest()[:20]
    limitations = ["association, not causal effect", "temporal matching tolerance applies"]
    state = "COMPLETED"
    metrics: dict = {"matching_tolerance_hours": tolerance_hours, "unit": next(iter(units), None)}
    if len(pairs) < MIN_ASSOCIATION_PAIRS:
        state = "INSUFFICIENT_SAMPLE"
        limitations.append(f"at least {MIN_ASSOCIATION_PAIRS} independent paired dates required")
    elif relation_status != "VALIDATED_HYDROLOGICAL_LINK":
        state = "INSUFFICIENT_LINKAGE"
        limitations.append("same-river topology does not establish reservoir gauge linkage")
    else:
        x = np.asarray([p["area_m2"] for p in pairs], dtype=float)
        y = np.asarray([p["value"] for p in pairs], dtype=float)
        if not np.isfinite(x).all() or not np.isfinite(y).all() or np.std(x) == 0 or np.std(y) == 0:
            state = "INSUFFICIENT_VARIATION"
            limitations.append("non-finite or constant values")
        else:
            metrics["pearson"] = float(np.corrcoef(x, y)[0, 1])
            metrics["spearman"] = float(np.corrcoef(_average_ranks(x), _average_ranks(y))[0, 1])
    return ScientificAnalysisResult(
        result_id, "TEMPORAL_ASSOCIATION", (reservoir_entity_id, station_entity_id),
        tuple(sorted({p["eo_evidence_id"] for p in pairs} | {p["dwh_evidence_id"] for p in pairs})),
        (), (dates[0], dates[-1]) if dates else (None, None), len(pairs), metrics,
        state, tuple(limitations), {"relation_status": relation_status,
                                    "analysis_label": "ASSOCIATION_NOT_CAUSAL"})
