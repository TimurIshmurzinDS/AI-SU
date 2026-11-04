"""Deterministic, read-only temporal analysis of published water masks.

No extrapolation from a sampling zone to a lake, no implicit scene processing,
and no joining different AOIs or processing profiles into a single trend.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from copy import deepcopy
from calendar import monthrange
from datetime import date, datetime
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo

from .descriptive import descriptive_diagnostics
from .trend import seasonal_trend_diagnostics

ENTITY = re.compile(r"ent_[A-Za-z0-9_-]{1,180}\Z")
PREFIX = "https://aiforenergy.kz/id/entity/"
EXACT_NAMES = {
    "Балхаш": {"балхаш", "озеро балхаш", "балқаш", "балқаш көлі", "balkhash", "lake balkhash", "ozero balkhash", "balkhash lake"},
    "Или": {"или", "иле", "река или", "река иле", "іле", "іле өзені", "ili", "ile", "river ili", "ili river", "reka ili"},
}
AREA_MARKERS = (
    "площад", "водное зеркало", "водного зеркала", "surface area", "surface-water area",
    "water extent", "аудан", "су айдыны", "су беті",
)
FULL_YEAR_MARKERS = (
    "полных год", "толық жыл", "full year",
)
ILI_COMPONENTS = (
    ("ILI_KAZAKHSTAN_RIVER", "Иле в пределах Казахстана"),
    ("ILI_DELTA", "Дельта Иле"),
)


def validate_period(entity_id: str, start: str, end: str) -> tuple[date, date]:
    if not ENTITY.fullmatch(entity_id):
        raise ValueError("INVALID_CANONICAL_ENTITY_ID")
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if last < first or (last - first).days > 366 * 5:
        raise ValueError("AREA_ANALYSIS_WINDOW_MUST_BE_ORDERED_AND_AT_MOST_FIVE_YEARS")
    return first, last


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def _months(first: date, last: date) -> list[str]:
    result = []
    current = first.replace(day=1)
    while current <= last:
        result.append(current.strftime("%Y-%m"))
        current = date(current.year + (current.month == 12), current.month % 12 + 1, 1)
    return result


def _change(first: float, last: float) -> dict:
    return {"change_km2": round(last - first, 6),
            "change_percent": round((last - first) / first * 100, 3) if first else None}


def analyze_surface_area(entity_id: str, start: str, end: str, *, products: list[dict] | None = None) -> dict:
    first, last = validate_period(entity_id, start, end)
    if products is None:
        from .archive_analysis import analyze_archive_surface_area
        from .national_registry import load_configured_registry
        from .archive_analysis import ENTITY_SCOPES
        national_registry = None if entity_id in ENTITY_SCOPES else load_configured_registry()
        if national_registry is not None:
            # A configured national registry owns this read path. An absent or
            # unprocessed entity is explicit NO_DATA; legacy products cannot
            # silently supply an unrelated row or point geometry.
            return analyze_archive_surface_area(entity_id, start, end, registry=national_registry)
        try:
            full_extent = analyze_archive_surface_area(entity_id, start, end)
        except ValueError as exc:
            if str(exc) != "FULL_EXTENT_ENTITY_NOT_SUPPORTED":
                raise
        else:
            if full_extent.get("state") != "NO_DATA" or full_extent.get("jobs"):
                return full_extent
        from .products import satellite_product_catalog
        products = satellite_product_catalog(entity_id=entity_id, start=start, end=end)["items"]
    months = _months(first, last)
    groups: dict[tuple, list[dict]] = {}
    excluded = []
    seen = set()
    label = entity_id
    for item in sorted(products, key=lambda row: str(row.get("product_id") or "")):
        if (item.get("entity") or {}).get("entity_id") != entity_id:
            continue
        if item.get("product_type") != "SATELLITE_WATER_MASK":
            continue
        try:
            acquired = date.fromisoformat(str(item.get("acquisition_datetime") or "")[:10])
        except ValueError:
            excluded.append({"product_id": item.get("product_id"), "reason": "INVALID_ACQUISITION_DATE"})
            continue
        if not first <= acquired <= last:
            continue
        label = (item.get("entity") or {}).get("canonical_name") or label
        roles, quality, method = item.get("roles") or {}, item.get("quality") or {}, item.get("processing") or {}
        observation, zone = roles.get("surface_area_observation") or {}, roles.get("analysis_zone") or {}
        value = _number(observation.get("value"))
        valid, coverage = _number(quality.get("valid_pixel_fraction")), _number(quality.get("scene_coverage_fraction"))
        science = str(quality.get("scientific_validation") or "UNKNOWN")
        reason = None
        if ((item.get("entity") or {}).get("status") not in {None, "ACTIVE"}
                or "CANONICAL_ENTITY_ORPHANED" in (item.get("blockers") or [])):
            reason = "CANONICAL_ENTITY_NOT_ACTIVE"
        elif quality.get("processing") != "USABLE" or science.startswith("INVALIDATED"):
            reason = "PROCESSING_NOT_CURRENT"
        elif observation.get("metric") not in {"water_area_valid_aoi_km2", "surface_water_area"} or observation.get("unit") != "km2":
            reason = "NOT_SURFACE_AREA_KM2"
        elif value is None or value < 0:
            reason = "INVALID_AREA"
        elif valid is None or coverage is None or not .95 <= valid <= 1 or not .95 <= coverage <= 1:
            reason = "INSUFFICIENT_OR_UNKNOWN_COVERAGE"
        elif not all((zone.get("spatial_id"), zone.get("checksum"), method.get("method_version"), method.get("parameters_hash"))):
            reason = "COMPARABILITY_METADATA_MISSING"
        if reason:
            excluded.append({"product_id": item.get("product_id"), "reason": reason})
            continue
        key = (zone["spatial_id"], zone["checksum"], method["method_version"], method["parameters_hash"], observation["metric"])
        scene = (roles.get("scene_footprint") or {}).get("scene_id")
        if not scene:
            excluded.append({"product_id": item.get("product_id"), "reason": "SOURCE_SCENE_MISSING"})
            continue
        if (key, scene) in seen:
            excluded.append({"product_id": item.get("product_id"), "reason": "DUPLICATE_SCENE_PROFILE"})
            continue
        seen.add((key, scene))
        artifact_id = str((item.get("artifact") or {}).get("artifact_id") or "")
        groups.setdefault(key, []).append({
            "product_id": item.get("product_id"), "date": acquired.isoformat(), "area_km2": value,
            "acquisition_datetime": item["acquisition_datetime"], "scene_id": scene,
            "artifact_id": artifact_id if re.fullmatch(r"eo-[A-Za-z0-9_-]{1,100}", artifact_id) else None,
            "valid_pixel_fraction": valid, "scene_coverage_fraction": coverage,
            "scientific_validation": science, "provenance": item.get("provenance") or {},
        })
    series, warnings = [], ["SURFACE_AREA_NOT_VOLUME", "NO_CAUSAL_ATTRIBUTION", "NOT_TOTAL_WATERBODY_AREA"]
    for key, rows in sorted(groups.items()):
        rows.sort(key=lambda row: (row["date"], str(row["product_id"])))
        monthly = []
        for month in months:
            samples = [row for row in rows if row["date"].startswith(month)]
            # Multiple overlapping tiles or re-observations on the same day
            # must not give that day extra statistical weight.
            days = sorted({row["date"] for row in samples})
            daily = [median([row["area_km2"] for row in samples if row["date"] == day]) for day in days]
            monthly.append({"month": month, "area_km2": median(daily) if daily else None, "observed_days": len(days),
                            "sample_count": len(samples), "product_ids": [row["product_id"] for row in samples]})
        observed = [row for row in monthly if row["area_km2"] is not None]
        seasonal = []
        by_month = {row["month"]: row for row in observed}
        for row in observed:
            previous_month = f"{int(row['month'][:4]) - 1}{row['month'][4:]}"
            previous = by_month.get(previous_month)
            if previous:
                seasonal.append({"from": previous_month, "to": row["month"],
                                 **_change(previous["area_km2"], row["area_km2"])})
        summary = {"observation_count": len(rows), "observed_months": len(observed), "expected_months": len(months),
                   "missing_months": [row["month"] for row in monthly if row["area_km2"] is None],
                   "first_observed_date": rows[0]["date"], "last_observed_date": rows[-1]["date"],
                   "min_km2": min(row["area_km2"] for row in rows), "max_km2": max(row["area_km2"] for row in rows),
                   "change_km2": None, "change_percent": None,
                   "endpoint_comparison_is_not_trend": True}
        if len(observed) > 1:
            summary.update(_change(observed[0]["area_km2"], observed[-1]["area_km2"]))
        if any(not row["scientific_validation"].startswith("VALIDATED") for row in rows):
            warnings.append("SCIENTIFIC_VALIDATION_INCOMPLETE")
        series.append({"series_id": hashlib.sha256(json.dumps(key).encode()).hexdigest()[:16],
                       "aoi_spatial_id": key[0], "aoi_checksum": key[1], "method_version": key[2],
                       "parameters_hash": key[3], "metric": key[4], "scope": "BOUNDED_ANALYSIS_ZONE",
                       "monthly": monthly, "observations": rows, "summary": summary,
                       "seasonal_comparisons": seasonal,
                       "descriptive_diagnostics": descriptive_diagnostics(monthly, rows),
                       "trend_diagnostics": seasonal_trend_diagnostics(monthly)})
    if len(series) > 1:
        warnings.append("INCOMPARABLE_PROCESSING_GROUPS")
    if any(item["summary"]["missing_months"] for item in series):
        warnings.append("TEMPORAL_COVERAGE_INCOMPLETE")
    result = {"schema_version": 1, "kind": "surface_area_analysis", "entity_id": entity_id,
              "entity_iri": PREFIX + entity_id, "label": label, "start": start, "end": end,
              "state": "NO_DATA" if not series else "COMPLETE" if all(not item["summary"]["missing_months"] for item in series) else "PARTIAL",
              "aggregation": "monthly_median_of_daily_medians", "minimum_coverage_fraction": .95,
              "series": series, "excluded": excluded, "warnings": sorted(set(warnings)),
              "read_only": True, "processing_jobs_started": 0,
              "methodology": "Monthly median of daily medians of usable, >=95% scene and valid-pixel coverage observations within a fixed AOI and processing profile. Overlapping tiles on one date do not overweight that day. No gap filling. Endpoint changes are descriptive, not a long-term trend or causal result."}
    result["analysis_id"] = hashlib.sha256(json.dumps(result, sort_keys=True, default=str).encode()).hexdigest()[:24]
    return result


def _registered_name_mentions(text: str, registry: dict | None) -> list[str]:
    if not registry:
        return []
    normalized_text = unicodedata.normalize("NFKC", text).casefold()
    matches = []
    for row in registry.get("records", []):
        for alias in {row.get("label", ""), *(row.get("aliases") or [])}:
            if not isinstance(alias, str) or not alias.strip():
                continue
            normalized_alias = unicodedata.normalize("NFKC", alias).casefold().strip()
            if not normalized_alias:
                continue
            pattern = re.sub(r"\\\ ", r"\\s+", re.escape(normalized_alias))
            match = re.search(rf"(?<!\w){pattern}(?!\w)", normalized_text)
            if match:
                matches.append((match.start(), -len(normalized_alias), alias.strip()))
    found, seen = [], set()
    for _, _, alias in sorted(matches):
        key = " ".join(unicodedata.normalize("NFKC", alias).casefold().split())
        if key not in seen:
            found.append(alias)
            seen.add(key)
    return found


def surface_area_request(question: str, *, today: date | None = None, water_context: dict | None = None,
                         registry: dict | None = None) -> dict | None:
    text = question.casefold()
    if not any(marker in text for marker in AREA_MARKERS):
        return None
    today = today or datetime.now(ZoneInfo("Asia/Qyzylorda")).date()
    queries = []
    if any(marker in text for marker in ("балхаш", "балқаш", "balkhash")):
        queries.append("Балхаш")
    if re.search(r"\b(иле|или|іле|ile|ili)\b", text):
        queries.append("Или")
    queries.extend(_registered_name_mentions(text, registry))
    queries = list(dict.fromkeys(queries))
    selection = (water_context or {}).get("selection") or {}
    selected = selection.get("canonical_entity_id")
    if not queries and not selected:
        return None
    dates = re.findall(r"\b\d{4}-\d{2}-\d{2}\b", text)
    years = re.search(r"\b(20\d{2})\s*[-–—]\s*(20\d{2})\b", text)
    if len(dates) >= 2:
        start, end = dates[:2]
    elif years:
        start, end = years[1] + "-01-01", years[2] + "-12-31"
    else:
        count = re.search(r"\b([1-5])\s*(?:год|лет|жыл|year)", text)
        word_counts = {"три": 3, "үш": 3, "three": 3}
        word_count = next((value for word, value in word_counts.items() if re.search(rf"\b{word}\b", text)), None)
        n = int(count[1]) if count else word_count or 3
        if any(marker in text for marker in FULL_YEAR_MARKERS):
            end_year = today.year
            start, end = f"{end_year - n + 1}-01-01", f"{end_year}-12-31"
        else:
            year = today.year - n
            start = today.replace(year=year, day=min(today.day, monthrange(year, today.month)[1])).isoformat()
            end = today.isoformat()
    return {"queries": queries or [selected], "start": start, "end": end}


def _split_ili_attachments(analysis: dict) -> list[dict]:
    scoped = {
        str(series.get("object_scope")): series
        for series in analysis.get("series") or []
        if series.get("object_scope")
    }
    if not scoped and not any(job.get("object_scope") for job in analysis.get("jobs") or []):
        return [analysis]
    result = []
    for scope, label in ILI_COMPONENTS:
        item = deepcopy(analysis)
        series = [scoped[scope]] if scope in scoped else []
        jobs = [job for job in analysis.get("jobs") or [] if job.get("object_scope") == scope]
        item.update(label=label, series=series, jobs=jobs)
        if series:
            monthly = series[0].get('monthly') or []
            integrity_failed = (any(row.get('quality_state') == 'INTEGRITY_FAILED' for row in monthly)
                                or any(job.get('publication_state') == 'INTEGRITY_FAILED' for job in jobs))
            incomplete = (bool(series[0].get("summary", {}).get("missing_months"))
                          or not monthly or any(row.get('quality_state') != 'COMPLETE' for row in monthly))
            unfinished = any(job.get("state") not in {"COMPLETE", "COMPLETED_WITH_GAPS"} for job in jobs)
            item["state"] = 'INTEGRITY_FAILED' if integrity_failed else "PARTIAL" if incomplete or unfinished else "COMPLETE"
        else:
            item["state"] = "PROCESSING" if jobs else "NO_DATA"
        item["analysis_id"] = hashlib.sha256(
            json.dumps({"parent": analysis.get("analysis_id"), "scope": scope}, sort_keys=True).encode()
        ).hexdigest()[:24]
        result.append(item)
    return result


def prepare_surface_area_attachments(question: str, water_context: dict | None = None) -> list[dict]:
    from .national_registry import load_configured_registry, resolve_registry_entity
    try:
        registry = load_configured_registry()
    except (OSError, ValueError):
        # The v1 Ili/Balkhash route remains usable if the optional v2 registry
        # is absent or invalid; national candidates cannot be resolved here.
        registry = None
    request = surface_area_request(question, water_context=water_context, registry=registry)
    if request is None:
        return []
    from backend.analytics.service import graph_search
    attachments = []
    analyzed_entity_ids = set()
    for query in request["queries"][:2]:
        try:
            if ENTITY.fullmatch(query):
                entity_id = query
            else:
                resolution = resolve_registry_entity(registry, query) if registry else {"state": "NOT_REGISTERED"}
                if resolution["state"] == "RESOLVED":
                    entity_id = resolution["record"]["entity_id"]
                elif resolution["state"] == "AMBIGUOUS":
                    attachments.append({"kind": "surface_area_analysis", "label": query, "state": "UNRESOLVED",
                                        "series": [], "warnings": ["NATIONAL_ENTITY_AMBIGUOUS"],
                                        "candidates": resolution["candidates"], **request})
                    continue
                else:
                    wanted_type = "lake" if query == "Балхаш" else "river"
                    candidates = [row for row in graph_search(query, limit=20)["results"]
                                  if str(row.get("type") or "").casefold().rsplit("/", 1)[-1] == wanted_type
                                  and " ".join(str(row.get("label") or "").casefold().split()) in EXACT_NAMES[query]
                                  and str(row.get("iri") or "").startswith(PREFIX)]
                    ids = sorted({row["iri"][len(PREFIX):] for row in candidates})
                    if len(ids) != 1:
                        attachments.append({"kind": "surface_area_analysis", "label": query, "state": "UNRESOLVED",
                                            "series": [], "warnings": ["CANONICAL_ENTITY_AMBIGUOUS_OR_MISSING"], **request})
                        continue
                    entity_id = ids[0]
            if entity_id in analyzed_entity_ids:
                continue
            analyzed_entity_ids.add(entity_id)
            analysis = analyze_surface_area(entity_id, request["start"], request["end"])
            attachments.extend(_split_ili_attachments(analysis) if query == "Или" else [analysis])
        except Exception as exc:
            # An unavailable data source must not make an unrelated chat fail,
            # nor be represented as a successful empty measurement.
            attachments.append({"kind": "surface_area_analysis", "label": query, "state": "UNAVAILABLE",
                                "series": [], "warnings": ["AREA_ANALYSIS_SOURCE_UNAVAILABLE"],
                                "error_type": type(exc).__name__, **request})
    return attachments


def surface_area_markdown(analyses: list[dict]) -> str:
    """Evidence-only appendix, also usable when no language model is available."""
    lines = ["# Динамика водной поверхности — проверяемые расчёты", "",
             "Каждая площадь относится к явно версионированной аналитической территории; её охват указан для каждой серии. "
             "Это не объём воды. Изменение между датами не доказывает долгосрочный тренд или его причины.", ""]
    for item in analyses:
        lines += [f"## {item.get('label') or item.get('entity_id')}", "",
                  f"Запрошенный период: {item.get('start')} — {item.get('end')}. Статус: {item['state']}.", ""]
        if not item.get("series"):
            jobs = item.get("jobs") or []
            if jobs:
                lines += ["Численная площадь ещё не опубликована: полнотерриториальная обработка не завершена. "
                          "Незавершённые плитки не превращаются в нулевые значения.", "",
                          "Ход воспроизводимых пакетных задач:", ""]
                for job in jobs:
                    lines.append(
                        f"- `{job.get('component_id') or job.get('job_id')}`: "
                        f"{job.get('completed_tile_tasks', 0)} из {job.get('total_tile_tasks', 0)} плиток; "
                        f"состояние `{job.get('state')}`."
                    )
                lines.append("")
            else:
                lines += ["Сопоставимый временной ряд не опубликован или источник недоступен. "
                          "Численные изменения не рассчитаны. Нужна загрузка и обработка исторических снимков "
                          "по одной зоне и методике с проверкой облачности и покрытия.", ""]
        for series in item.get("series") or []:
            summary = series["summary"]
            series_label = {"BALKHASH_LAKE": "Озеро Балхаш", **dict(ILI_COMPONENTS)}.get(
                series.get("object_scope"), "Аналитическая серия",
            )
            geometry_role = series.get("geometry_role")
            geometry_label = {
                "SEARCH_ENVELOPE": "поисковый конверт/коридор, не физическая граница объекта",
                "ANALYTICAL_BOUNDARY": "аналитическая граница, не утверждённый физический контур объекта",
                "PHYSICAL_REFERENCE_GEOMETRY": "опорная физическая геометрия, не береговая линия на дату снимка",
            }.get(geometry_role, "геометрия аналитического расчёта с явно указанным AOI")
            if series.get("scope") == "FULL_REQUESTED_AOI":
                scope_label = (
                    "Полностью обработана запрошенная аналитическая зона "
                    f"({geometry_label}); это не площадь всего физического водного объекта "
                    "и не его официальная площадь. "
                    "Валидное покрытие снимками меняется по месяцам и указано отдельно"
                )
            else:
                scope_label = (
                    "ограниченная выборка внутри аналитической зоны "
                    f"({geometry_label}); не весь водный объект"
                )
            lines += [f"### {series_label}", "", f"Пространственный охват: {scope_label}.",
                      f"Зона: `{series['aoi_spatial_id']}`; метод: `{series['method_version']}`.", "",
                      f"Данные: {summary['first_observed_date']} — {summary['last_observed_date']}; "
                      f"наблюдений {summary['observation_count']}; месяцев с данными "
                      f"{summary['observed_months']} из {summary['expected_months']}.", ""]
            if series.get("scope") == "FULL_REQUESTED_AOI":
                lines += [f"В сравнительную статистику включено месяцев: "
                          f"{summary.get('comparative_observed_months', 'не определено')} из "
                          f"{summary['expected_months']}.", "",
                          "Сравнительная статистика использует только полные календарные месяцы "
                          "с достаточным валидным покрытием. Оценки месяцев с облаками или льдом "
                          "сохранены вместе с границами неопределённости, но не подменяют "
                          "сопоставимые измерения.", ""]
            if summary.get("min_km2") is None or summary.get("max_km2") is None:
                lines += ["Нет сопоставимых численных измерений в опубликованных месяцах; "
                          "отсутствующие значения не заменены нулями.", ""]
            else:
                lines += [f"Минимум / максимум наблюдений: {summary['min_km2']:g} / {summary['max_km2']:g} км².", ""]
            if summary["change_km2"] is not None:
                percent = f"{summary['change_percent']:g}%" if summary["change_percent"] is not None else "процент не определён при нулевой базе"
                comparison_label = (
                    "Разница крайних сопоставимых месячных композитов "
                    f"({summary.get('comparison_start_month')} → {summary.get('comparison_end_month')})"
                    if series.get("scope") == "FULL_REQUESTED_AOI"
                    else "Разница первой и последней месячных медиан"
                )
                lines += [f"{comparison_label}: {summary['change_km2']:+g} км² ({percent}). "
                          "Это сравнение доступных крайних месяцев, не оценка тренда за весь запрошенный период.", ""]
            if series["seasonal_comparisons"]:
                lines += ["Сравнение одинаковых месяцев соседних лет:", "", "| Период | Изменение, км² |", "|---|---:|"]
                lines += [f"| {row['from']} → {row['to']} | {row['change_km2']:+g} |" for row in series["seasonal_comparisons"]]
                lines.append("")
            descriptive = series.get("descriptive_diagnostics") or {}
            if descriptive.get("status") == "AVAILABLE":
                cv = descriptive.get('coefficient_of_variation_percent')
                cv_text = f'CV {cv:g}%' if cv is not None else 'CV не определён при нулевой средней площади'
                lines += [
                    "Описательная статистика наблюдаемых месяцев:", "",
                    f"- среднее / медиана: {descriptive['mean_km2']:g} / {descriptive['median_km2']:g} км²;",
                    f"- стандартное отклонение: {descriptive['standard_deviation_km2']:g} км²; "
                    f"{cv_text};",
                    f"- 10–90 перцентиль: {descriptive['p10_km2']:g}…{descriptive['p90_km2']:g} км².",
                    "",
                    "CV — коэффициент временной вариации, а не точность классификации. "
                    "Он включает сезонность и межгодовые различия; большой CV сам по себе не доказывает ошибку "
                    "и не должен уменьшаться искусственным сглаживанием.",
                ]
                if descriptive.get("mean_valid_pixel_fraction") is not None:
                    lines.append(
                        f"- среднее / минимальное валидное покрытие: "
                        f"{descriptive['mean_valid_pixel_fraction'] * 100:g}% / "
                        f"{descriptive['minimum_valid_pixel_fraction'] * 100:g}%."
                    )
                    lines.append(
                        "Высокое валидное покрытие AOI не является точностью выделения воды: "
                        "неизвестная часть большой территории может быть существенной относительно площади воды. "
                        "Границы по неизвестным пикселям не учитывают ошибки классификации и аналитического контура."
                    )
                if descriptive.get("mean_classification_band_width_km2") is not None:
                    lines.append(
                        f"- средняя / максимальная ширина границ классификации: "
                        f"{descriptive['mean_classification_band_width_km2']:g} / "
                        f"{descriptive['maximum_classification_band_width_km2']:g} км²."
                    )
                for key, label in (("largest_yoy_gain", "Наибольший межгодовой прирост"),
                                   ("largest_yoy_loss", "Наибольшее межгодовое снижение")):
                    row = descriptive.get(key)
                    if row:
                        lines.append(
                            f"- {label}: {row['from']} → {row['to']}: "
                            f"{row['change_km2']:+g} км²"
                            + (f" ({row['change_percent']:+g}%)" if row.get("change_percent") is not None else "")
                            + "."
                        )
                lines += ["", "Пропуски не заполнены; описательная статистика не устанавливает тренд или причины изменения.", ""]
            diagnostic = series.get("trend_diagnostics") or {}
            if diagnostic.get("status") == "AVAILABLE":
                lines += [
                    "Сезонно скорректированная статистическая диагностика:", "",
                    f"- наклон: {diagnostic['slope_km2_per_year']:+g} км²/год; "
                    f"95% ДИ {diagnostic['slope_ci95_low']:+g}…{diagnostic['slope_ci95_high']:+g};",
                    f"- R²: {diagnostic['r_squared']:g}; p: {diagnostic['p_value']:g}; "
                    f"Kendall τ: {diagnostic['kendall_tau']:g};",
                    f"- устойчивость к границам площади: `{diagnostic['interpretation']}`.", "",
                    "Диагностика использует календарные месячные фиксированные эффекты, не заполняет пропуски "
                    "и не устанавливает причины изменения. Интервал наклона OLS не учитывает временную "
                    "автокорреляцию; границы классификации не являются доверительным интервалом "
                    "статистической ошибки площади.", "",
                ]
                lower_slope = diagnostic.get("lower_bound_slope_km2_per_year")
                upper_slope = diagnostic.get("upper_bound_slope_km2_per_year")
                if (isinstance(lower_slope, (int, float)) and not isinstance(lower_slope, bool)
                        and isinstance(upper_slope, (int, float)) and not isinstance(upper_slope, bool)
                        and math.isfinite(lower_slope) and math.isfinite(upper_slope)
                        and lower_slope <= upper_slope):
                    lines += [
                        f"- Диапазон наклона по границам классификации: "
                        f"{lower_slope:g}…{upper_slope:g} км²/год. Это диапазон чувствительности "
                        "оценки тренда к помесячным границам площади, не доверительный интервал.", "",
                    ]
            else:
                lines += [
                    f"Статистическая диагностика тренда недоступна: наблюдаемых месяцев "
                    f"{diagnostic.get('observed_months', 0)}, требуется не менее "
                    f"{diagnostic.get('required_observed_months', 24)}.", "",
                ]
            if summary["missing_months"]:
                lines += ["Месяцы без данных: " + ", ".join(summary["missing_months"]) + ".", ""]
        if "PARTIAL_CALENDAR_MONTHS_EXCLUDED_FROM_COMPARATIVE_STATISTICS" in item.get("warnings", []):
            lines += ["Неполные календарные месяцы показаны, но исключены из годовых, сезонных, "
                      "описательных и трендовых сравнений.", ""]
        if "ICE_LIMITED_MONTHS" in item.get("warnings", []):
            lines += ["В ряду есть месяцы, ограниченные льдом. Лёд оставлен неизвестной площадью, "
                      "не заменён сушей или нулевой площадью воды.", ""]
        if "SCIENTIFIC_VALIDATION_INCOMPLETE" in item.get("warnings", []):
            lines += ["Расчётные результаты не прошли независимую научную валидацию.", ""]
    return "\n".join(lines)
