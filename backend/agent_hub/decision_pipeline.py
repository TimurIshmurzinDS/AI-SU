from __future__ import annotations

import json
import os
import re
import hashlib
import time
from dataclasses import replace
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from dotenv import load_dotenv

from .adaptive_evidence import (
    AdaptiveCrossStorePlanner,
    ClaimEvidenceLink,
    DecisionState,
    EvidenceRequirementAnalyzer,
    EvidenceSufficiencyController,
    EpistemicType,
    compute_aggregate,
    detect_evidence_conflicts,
    quality_profiles_from_bundle,
    validate_claims,
    apply_trace_metrics,
    as_json,
    evidence_items_from_bundle,
)
from .profiler import platform_snapshot, source_coverage
from .evidence_validator import EvidenceValidator
from .evidence_consistency import EvidenceConsistencyValidator
from .evidence_contract import (
    build_evidence_state,
    build_regeneration_user,
    render_evidence_state,
    safe_evidence_response,
    validate_synthesis_draft,
)
from .deterministic_envelope import (
    build_anthropic_synthesis_view,
)
from .prompts.claude_system import (
    CLAUDE_SYSTEM_PROMPT_VERSION,
    claude_synthesis_system,
)
from .retrieval import (
    data_catalog,
    describe_dataset,
    graph_neighborhood,
    graph_schema,
    run_readonly_sparql,
    run_readonly_sql,
    search_graph,
)


ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

MAX_SQL_QUERIES = 4
MAX_SPARQL_QUERIES = 3
MAX_GRAPH_SEARCH_TERMS = 8
MAX_GRAPH_NEIGHBORHOODS = 6
MAX_RETRIEVAL_TIME_MS = 30_000

OUT_OF_SCOPE_OBJECTS = {
    "irtysh": "Irtysh",
    "иртыш": "Иртыш",
    "иртыше": "Иртыш",
    "иртыша": "Иртыш",
    "syr darya": "Syr Darya",
    "syrdarya": "Syr Darya",
    "сырдарья": "Сырдарья",
    "сырдарье": "Сырдарья",
    "сырдарьи": "Сырдарья",
    "ishim": "Ishim",
    "ишим": "Ишим / Ishim",
    "ишиме": "Ишим / Ishim",
    "ишима": "Ишим / Ishim",
    "есиль": "Есиль / Ishim",
    "tobol": "Tobol",
    "тобол": "Тобол",
    "тоболе": "Тобол",
    "тобола": "Тобол",
    "bukhtarma": "Bukhtarma",
    "buhtarma": "Bukhtarma",
    "бухтарма": "Бухтарма",
    "бухтарме": "Бухтарма",
    "бухтармы": "Бухтарма",
}


def out_of_scope_object(question: str) -> str | None:
    normalized = " ".join(str(question or "").casefold().replace("ё", "е").split())
    for alias, label in OUT_OF_SCOPE_OBJECTS.items():
        if re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", normalized):
            return label
    return None


def _json_default(value: Any) -> str:
    return str(value)


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []

    for value in values:
        text = str(value or "").strip()
        key = text.lower()

        if not text or key in seen:
            continue

        seen.add(key)
        result.append(text)

    return result


def _extract_json_object(text_value: str) -> dict[str, Any]:
    """
    Parse strict JSON, but tolerate markdown fences / a small amount of
    model narration around the object.
    """
    value = str(text_value or "").strip()

    value = re.sub(
        r"^```(?:json)?\s*",
        "",
        value,
        flags=re.I,
    )
    value = re.sub(
        r"\s*```$",
        "",
        value,
    ).strip()

    try:
        parsed = json.loads(value)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    start = value.find("{")
    end = value.rfind("}")

    if start == -1 or end == -1 or end <= start:
        raise ValueError(
            "LLM did not return a JSON object"
        )

    parsed = json.loads(
        value[start : end + 1]
    )

    if not isinstance(parsed, dict):
        raise ValueError(
            "LLM JSON root must be an object"
        )

    return parsed


def _compact_catalog(
    catalog: dict[str, Any],
) -> dict[str, Any]:
    datasets = []

    for item in catalog.get("datasets", []):
        datasets.append(
            {
                "name": item.get("name"),
                "kind": item.get("kind"),
                "row_count": item.get("row_count"),
                "columns": [
                    {
                        "name": column.get("name"),
                        "type": column.get("type"),
                    }
                    for column in item.get(
                        "columns",
                        [],
                    )
                ],
                "primary_key": item.get(
                    "primary_key",
                    [],
                ),
                "foreign_keys": item.get(
                    "foreign_keys",
                    [],
                ),
            }
        )

    return {
        "database": catalog.get(
            "database",
            "hydro_dwh",
        ),
        "dataset_count": len(datasets),
        "datasets": datasets,
    }


def _compact_graph_schema(
    schema: dict[str, Any],
) -> dict[str, Any]:
    return {
        "semantic_graph": schema.get(
            "semantic_graph"
        ),
        "types": (
            schema.get("types")
            or []
        )[:80],
        "predicates": (
            schema.get("predicates")
            or []
        )[:100],
    }


def _valid_http_iri(value: Any) -> bool:
    text_value = str(value or "").strip()

    if not text_value.startswith(
        ("http://", "https://")
    ):
        return False

    try:
        parsed = urlparse(text_value)
    except Exception:
        return False

    return bool(
        parsed.scheme
        and parsed.netloc
    )


ENTITY_IRI_RE = re.compile(
    r"^https?://aiforenergy\.kz/id/entity/(?P<entity_id>ent_[0-9a-f]{32})$",
    re.I,
)


def _broad_generation_summary(question: str) -> dict[str, Any] | None:
    """Answer the unqualified generation request from the scoped DWH only."""
    normalized = " ".join(question.casefold().strip(" .!?\n").split())
    if normalized not in {"дай информацию по выработке энергии", "информация по выработке энергии"}:
        return None
    sql = ("SELECT station_name, year, quarter, generation_value, generation_unit, "
           "unit_status, source_name FROM vw_hydropower_generation_registry "
           "ORDER BY year DESC, station_name, quarter LIMIT 120")
    try:
        result = run_readonly_sql(sql, limit=120)
    except Exception as exc:
        reason = type(exc).__name__  # No raw DB URLs or credentials in reports.
        return {"report": ("# Выработка энергии\n\nНе удалось получить данные из DWH. "
                           f"Причина: {reason}. Показатели не выдуманы."),
                "decision_state": "PARTIAL", "demand": {"intent": "generation_summary", "need_dwh": True,
                                                         "need_graph": False},
                "evidence": {"dwh": {"sql_failures": [{"error_type": reason}], "sql_results": []}},
                "metadata": {"retrieval": "dwh_only", "synthesis_skipped": True,
                             "llm_usage": "none_deterministic_path"}}
    rows = result.get("rows") or []
    years = sorted({row.get("year") for row in rows if row.get("year") is not None})
    stations = {str(row.get("station_name")) for row in rows if row.get("station_name")}
    lines = ["# Выработка энергии", "", "Источник: DWH, vw_hydropower_generation_registry.",
             f"Доступные строки: {len(rows)}; станции: {len(stations)}; годы: {', '.join(map(str, years)) or 'нет данных'}.",
             "Значения приведены по отдельным станциям и кварталам; единицы не смешиваются и не суммируются.", ""]
    for row in rows[:20]:
        lines.append(f"- {row.get('station_name') or '—'}, {row.get('year') or '—'} Q{row.get('quarter') or '—'}: "
                     f"{row.get('generation_value') if row.get('generation_value') is not None else 'нет числового значения'} "
                     f"{row.get('generation_unit') or '(единица не подтверждена)'} "
                     f"[{row.get('unit_status') or 'unit status unknown'}; {row.get('source_name') or 'source unknown'}]")
    if len(rows) == 120:
        lines.append("\nВыведены первые 120 доступных строк; полный временной охват может быть шире.")
    complete = bool(rows) and len(rows) < 120 and all(row.get("generation_unit") for row in rows)
    return {"report": "\n".join(lines), "decision_state": "ANSWER" if complete else "PARTIAL",
            "demand": {"intent": "generation_summary", "need_dwh": True, "need_graph": False},
            "evidence": {"dwh": {"sql_results": [{"name": "generation_summary", "result": result}],
                                 "selected_dataset_descriptions": [{"name": "vw_hydropower_generation_registry"}]}},
            "metadata": {"retrieval": "dwh_only", "synthesis_skipped": True,
                         "llm_usage": "none_deterministic_path"}}


def _water_2026_summary(question: str) -> dict[str, Any] | None:
    """Bounded annual water evidence summary; never calls an external LLM."""
    normalized = " ".join(question.casefold().strip(" .!?\n").split())
    annual_request = re.search(
        r"(?:анализ|обзор|состояни\w*)\s+(?:водн\w*\s+ресурс\w*|гидролог\w*)[^0-9]{0,30}\b(20\d{2})\b",
        normalized,
    )
    if not annual_request:
        return None
    year = int(annual_request.group(1))
    if year < 2024 or year > 2026:
        return None
    start = f"{year}-01-01"
    end = f"{year + 1}-01-01"
    parameter_sql = (
        "SELECT parameter_name, unit, COUNT(*) AS record_count, "
        "COUNT(DISTINCT entity_id) AS entity_count, "
        "COUNT(DISTINCT observation_date) AS observation_days, "
        "MIN(value_numeric) AS minimum_value, AVG(value_numeric) AS average_value, "
        "MAX(value_numeric) AS maximum_value, "
        "MIN(observation_date) AS first_date, MAX(observation_date) AS last_date "
        "FROM vw_hydropost_observations "
        f"WHERE observation_date >= DATE '{start}' "
        f"AND observation_date < DATE '{end}' "
        "AND parameter_name IN ('water_level', 'discharge', 'inflow', 'release', "
        "'actual_volume', 'water_state') "
        "GROUP BY parameter_name, unit ORDER BY parameter_name, unit LIMIT 30"
    )
    station_sql = (
        "SELECT station_name, water_object_name, COUNT(*) AS record_count, "
        "COUNT(DISTINCT observation_date) AS observation_days, "
        "COUNT(DISTINCT parameter_name) AS parameter_count, "
        "MIN(observation_date) AS first_date, MAX(observation_date) AS last_date "
        "FROM vw_hydropost_observations "
        f"WHERE observation_date >= DATE '{start}' "
        f"AND observation_date < DATE '{end}' "
        "AND (value_numeric IS NOT NULL OR NULLIF(value_text, '') IS NOT NULL) "
        "GROUP BY station_name, water_object_name "
        "ORDER BY record_count DESC, station_name LIMIT 15"
    )
    monthly_sql = (
        "SELECT EXTRACT(MONTH FROM observation_date)::int AS month, parameter_name, unit, "
        "COUNT(*) FILTER (WHERE value_numeric IS NOT NULL) AS numeric_count, "
        "AVG(value_numeric) AS average_value, MIN(value_numeric) AS minimum_value, "
        "MAX(value_numeric) AS maximum_value "
        "FROM vw_hydropost_observations "
        f"WHERE observation_date >= DATE '{start}' AND observation_date < DATE '{end}' "
        "AND parameter_name IN ('water_level', 'discharge') "
        "GROUP BY EXTRACT(MONTH FROM observation_date), parameter_name, unit "
        "ORDER BY month, parameter_name LIMIT 36"
    )
    try:
        parameter_result = run_readonly_sql(parameter_sql, limit=30)
        station_result = run_readonly_sql(station_sql, limit=15)
        monthly_result = run_readonly_sql(monthly_sql, limit=36)
    except Exception as exc:
        reason = type(exc).__name__
        return {"report": (f"# Водные ресурсы: {year}\n\nDWH не удалось прочитать. "
                           f"Причина: {reason}. Числа не сформированы."),
                "decision_state": "PARTIAL", "demand": {"intent": "annual_water_analysis", "need_dwh": True},
                "evidence": {"dwh": {"sql_failures": [{"error_type": reason}], "sql_results": []}},
                "metadata": {"retrieval": "dwh_only", "synthesis_skipped": True,
                             "llm_usage": "none_deterministic_path"}}
    rows = parameter_result.get("rows") or []
    stations = station_result.get("rows") or []
    monthly = monthly_result.get("rows") or []
    dates = [str(row[key]) for row in rows for key in ("first_date", "last_date") if row.get(key)]
    total_records = sum(int(row.get("record_count") or 0) for row in rows)
    station_ids = max((int(row.get("entity_count") or 0) for row in rows), default=0)
    lines = ["# Фактический ответ", "", f"## Анализ водных ресурсов за {year} год", "",
             f"В выборке **{total_records} наблюдений** по **{station_ids} гидропостам**. "
             "Это анализ доступного мониторингового покрытия, а не оценка полного объёма водных запасов бассейна.",
             f"Фактический охват записей: {min(dates) if dates else 'нет данных'} — {max(dates) if dates else 'нет данных'}.",
             "", "## Показатели", ""]
    for row in rows:
        minimum = row.get("minimum_value") if row.get("minimum_value") is not None else "—"
        average = round(float(row["average_value"]), 2) if row.get("average_value") is not None else "—"
        maximum = row.get("maximum_value") if row.get("maximum_value") is not None else "—"
        lines.append(f"- **{row.get('parameter_name')}**: {row.get('record_count')} записей, "
                     f"{row.get('entity_count')} постов, {row.get('observation_days')} календарных дней, "
                     f"{row.get('first_date')} — {row.get('last_date')}; "
                     f"единица: {row.get('unit') or 'не задана'}; "
                     f"минимум/среднее/максимум: {minimum} / {average} / {maximum}.")
    lines += ["", "## Помесячная динамика доступных числовых наблюдений", ""]
    month_names = {1: "январь", 2: "февраль", 3: "март", 4: "апрель", 5: "май",
                   6: "июнь", 7: "июль", 8: "август", 9: "сентябрь", 10: "октябрь",
                   11: "ноябрь", 12: "декабрь"}
    for row in monthly:
        average = round(float(row["average_value"]), 2) if row.get("average_value") is not None else "—"
        lines.append(
            f"- {month_names.get(int(row['month']), row['month'])}, **{row.get('parameter_name')}**: "
            f"n={row.get('numeric_count')}, среднее {average} {row.get('unit') or ''}; "
            f"диапазон {row.get('minimum_value')}–{row.get('maximum_value')}."
        )
    lines += ["", "## Наиболее насыщенные наблюдениями посты", ""]
    for row in stations[:10]:
        lines.append(
            f"- **{row.get('station_name') or 'Без названия'}**"
            f" ({row.get('water_object_name') or 'водный объект не указан'}): "
            f"{row.get('record_count')} записей, {row.get('observation_days')} дней, "
            f"{row.get('parameter_count')} параметров; {row.get('first_date')} — {row.get('last_date')}."
        )
    full_year = bool(dates) and min(dates) <= start and max(dates) >= f"{year}-12-31"
    coverage_note = (
        "Наблюдения охватывают календарный год по крайним датам."
        if full_year else
        "Наблюдения не охватывают весь календарный год по крайним датам; годовой вывод является частичным."
    )
    lines += ["", "## Вывод", "",
              f"Доступные данные позволяют охарактеризовать наблюдаемые уровни/расходы и покрытие постов. {coverage_note}",
              "", "# Технические детали", "", "## Источник и границы", "",
              "PostgreSQL DWH, `vw_hydropost_observations`, бассейновая проекция; исходные документы связаны через `fact_provenance`.",
              "", "## Ограничения", "",
              "Показатели уровня, расхода, притока, сброса, состояния и объёма имеют разные физические смыслы и не суммируются. "
              "Для полного водного баланса дополнительно нужны согласованные осадки, испарение, водозабор, приток, отток и изменение запасов.",
              "Ответ рассчитан детерминированно из DWH; локальная модель не заменяет отсутствующие измерения предположениями."]
    requirements = [
        {"requirement_id": "HYDROLOGY_DATA", "evidence_type": "HYDROLOGY_DATA",
         "status": "SATISFIED" if rows else "MISSING",
         "evidence_ids": ["annual_parameter_coverage"] if rows else [],
         "reason": "year-filtered hydropost observations"},
        {"requirement_id": "NUMERIC", "evidence_type": "NUMERIC",
         "status": "SATISFIED" if total_records else "MISSING",
         "evidence_ids": ["annual_parameter_coverage", "annual_station_coverage", "annual_monthly_statistics"] if total_records else [],
         "reason": "aggregated observation and station coverage"},
        {"requirement_id": "TEMPORAL", "evidence_type": "TEMPORAL",
         "status": "SATISFIED" if dates else "MISSING",
         "evidence_ids": ["annual_parameter_coverage"] if dates else [], "reason": f"bounded to {year}"},
        {"requirement_id": "PROVENANCE", "evidence_type": "PROVENANCE",
         "status": "SATISFIED", "evidence_ids": ["annual_parameter_coverage", "annual_station_coverage"],
         "reason": "named basin-scoped DWH projection with fact provenance"},
    ]
    return {"report": "\n".join(lines), "decision_state": "PARTIAL",
            "demand": {"intent": "DOMAIN_OVERVIEW", "semantic_intents": ["DOMAIN_OVERVIEW"],
                       "need_dwh": True, "need_graph": False,
                       "time_constraints": {"start": start, "end": f"{year}-12-31"}},
            "evidence": {"dwh": {"sql_results": [
                                     {"name": "annual_parameter_coverage", "result": parameter_result},
                                     {"name": "annual_station_coverage", "result": station_result},
                                     {"name": "annual_monthly_statistics", "result": monthly_result}],
                                 "selected_dataset_descriptions": [
                                     {"name": "vw_hydropost_observations"}]},
                         "adaptive_evidence": {"query_intent": "DOMAIN_OVERVIEW",
                           "requirements": requirements,
                           "coverage": {"requirements": requirements, "decision": "PARTIAL",
                                        "missing_mandatory": ([] if rows else ["HYDROLOGY_DATA", "NUMERIC", "TEMPORAL"])}}},
            "metadata": {"retrieval": "deterministic_annual_water_analysis", "synthesis_skipped": True,
                         "llm_usage": "none_deterministic_path"}}


def _hpp_inventory_summary(question: str) -> dict[str, Any] | None:
    """Return canonical HPP inventory and only source-backed topology relations."""
    text = " ".join(str(question or "").casefold().split())
    if not any(marker in text for marker in ("гэс", "гидроэлектростан", "hpp", "hydropower")):
        return None
    if not any(marker in text for marker in (
        "какие", "перечис", "список", "что есть", "на каких рек", "где расположен", "inventory", "list",
    )):
        return None
    sql = """
        SELECT facility_name, river_name, reservoir_name, region_name,
               capacity_mw, status
        FROM vw_hydropower_topology
        ORDER BY facility_name
    """.strip()
    asks_capacity = any(marker in text for marker in ("самая мощ", "наиболее мощ", "максимальн мощ", "highest capacity"))
    asks_quarterly = any(marker in text for marker in ("квартальн", "по квартал", "quarter"))
    quarterly_sql = """
        WITH ordered AS (
          SELECT station_name, year, quarter, generation_value, generation_unit, unit_status,
                 LAG(generation_value) OVER (
                   PARTITION BY station_name, generation_unit, unit_status ORDER BY year, quarter
                 ) AS previous_value,
                 LAG(year * 4 + quarter) OVER (
                   PARTITION BY station_name, generation_unit, unit_status ORDER BY year, quarter
                 ) AS previous_index
          FROM vw_hydropower_generation_registry
          WHERE generation_value IS NOT NULL
        )
        SELECT station_name, year, quarter, generation_value, previous_value,
               generation_value - previous_value AS quarter_difference,
               generation_unit, unit_status
        FROM ordered
        WHERE previous_value IS NOT NULL AND year * 4 + quarter = previous_index + 1
        ORDER BY ABS(generation_value - previous_value) DESC, station_name, year, quarter
        LIMIT 20
    """.strip()
    try:
        result = run_readonly_sql(sql, limit=120)
        quarterly_result = run_readonly_sql(quarterly_sql, limit=20) if asks_quarterly else None
    except Exception as exc:
        return {
            "report": "# Фактический ответ\n\nНе удалось прочитать канонический реестр ГЭС из DWH.\n\n"
                      f"# Технические детали\n\nОшибка чтения: {type(exc).__name__}.",
            "decision_state": "PARTIAL", "demand": {"intent": "RESOURCE_INVENTORY", "need_dwh": True},
            "evidence": {"dwh": {"sql_results": [], "sql_failures": [{"error_type": type(exc).__name__}]}},
            "metadata": {"retrieval": "deterministic_hpp_inventory", "synthesis_skipped": True,
                         "llm_usage": "none_deterministic_path"},
        }
    rows = result.get("rows") or []
    with_river = sum(bool(row.get("river_name")) for row in rows)
    with_reservoir = sum(bool(row.get("reservoir_name")) for row in rows)
    with_capacity = sum(row.get("capacity_mw") is not None for row in rows)
    capacity_rows = [row for row in rows if row.get("capacity_mw") is not None]
    strongest = max(capacity_rows, key=lambda row: float(row["capacity_mw"])) if capacity_rows else None
    quarterly_rows = (quarterly_result or {}).get("rows") or []
    linked_only = "связан" in text and any(marker in text for marker in ("рек", "river"))
    displayed_rows = [row for row in rows if row.get("river_name")] if linked_only else rows
    lines = [
        "# Фактический ответ", "", "## ГЭС Иле–Балхашского бассейна", "",
        (f"С подтверждёнными реками связаны **{with_river} ГЭС** из {len(rows)} канонических объектов."
         if linked_only else
         f"В каноническом DWH зарегистрировано **{len(rows)} ГЭС**. Для **{with_river}** подтверждена "
         f"связь с рекой, для **{with_reservoir}** — с водохранилищем, для **{with_capacity}** указана мощность."), "",
    ]
    for row in displayed_rows:
        details = []
        if row.get("river_name"):
            details.append(f"река: {row['river_name']}")
        if row.get("reservoir_name"):
            details.append(f"водохранилище: {row['reservoir_name']}")
        if row.get("region_name"):
            details.append(f"регион: {row['region_name']}")
        if row.get("capacity_mw") is not None:
            details.append(f"мощность: {row['capacity_mw']} МВт")
        if row.get("status"):
            details.append(f"статус: {row['status']}")
        lines.append(f"- **{row.get('facility_name') or 'Без названия'}** — " +
                     ("; ".join(details) if details else "дополнительные атрибуты не подтверждены" ) + ".")
    if asks_capacity:
        lines += ["", "## Самая мощная ГЭС", ""]
        if strongest:
            lines.append(
                f"**{strongest.get('facility_name')} — {strongest.get('capacity_mw')} МВт**"
                f"; река: {strongest.get('river_name') or 'не подтверждена'}; "
                f"статус: {strongest.get('status') or 'не указан'}."
            )
        else:
            lines.append("Подтверждённые значения установленной мощности отсутствуют.")
    if asks_quarterly:
        lines += ["", "## Квартальная разница выработки", ""]
        if quarterly_rows:
            lines.append(
                f"Найдено **{len(quarterly_rows)}** наибольших последовательных квартальных изменений "
                "в пределах выведенного лимита."
            )
            for row in quarterly_rows[:10]:
                difference = (
                    round(float(row["quarter_difference"]), 3)
                    if row.get("quarter_difference") is not None else "—"
                )
                lines.append(
                    f"- **{row.get('station_name')}**, {row.get('year')} Q{row.get('quarter')}: "
                    f"{row.get('previous_value')} → {row.get('generation_value')}; "
                    f"разница {difference} "
                    f"{row.get('generation_unit') or '(единица не указана)'} "
                    f"[{row.get('unit_status') or 'unit status unknown'}]."
                )
        else:
            lines.append(
                "Последовательные кварталы с числовой выработкой не найдены; квартальную разницу вычислить нельзя."
            )
    missing_river = len(rows) - with_river
    lines += [
        "", "# Технические детали", "", "## Достаточность", "",
        f"Список ГЭС получен полностью из текущей канонической проекции. У **{missing_river} из {len(rows)}** "
        "нет активной source-backed `LOCATED_ON`-связи с рекой; река для них не додумывается.",
        "", "## Источник", "",
        "PostgreSQL DWH: `vw_hydropower_topology` (канонические ГЭС и активные evidence-backed relations)"
        + (", `vw_hydropower_generation_registry` (последовательные кварталы)." if asks_quarterly else "."),
    ]
    decision = "ANSWER" if rows and missing_river == 0 else "PARTIAL"
    requirements = [
        {"requirement_id": "HPP_INVENTORY", "evidence_type": "ENTITY",
         "status": "SATISFIED" if rows else "MISSING", "evidence_ids": ["hpp_inventory"] if rows else [],
         "reason": "canonical HPP topology projection"},
        {"requirement_id": "HPP_RIVER_RELATIONS", "evidence_type": "RELATION",
         "status": "SATISFIED" if rows and missing_river == 0 else "PARTIAL",
         "evidence_ids": ["hpp_inventory"] if with_river else [],
         "reason": f"source-backed river relation available for {with_river} of {len(rows)} HPPs"},
    ]
    return {
        "report": "\n".join(lines), "decision_state": decision,
        "demand": {"intent": "RESOURCE_INVENTORY", "semantic_intents": ["RESOURCE_INVENTORY"],
                   "need_dwh": True, "need_graph": False},
        "evidence": {"dwh": {"sql_results": ([{"name": "hpp_inventory", "result": result}] +
                                              ([{"name": "hpp_quarterly_changes", "result": quarterly_result}]
                                               if quarterly_result is not None else [])),
                              "sql_failures": []},
                     "adaptive_evidence": {"query_intent": "RESOURCE_INVENTORY",
                       "requirements": requirements,
                       "coverage": {"requirements": requirements, "decision": decision,
                                    "missing_mandatory": (["HPP_RIVER_RELATIONS"] if missing_river else [])}}},
        "metadata": {"retrieval": "deterministic_hpp_inventory", "synthesis_skipped": True,
                     "llm_usage": "none_deterministic_path"},
    }


def _water_object_inventory_summary(question: str) -> dict[str, Any] | None:
    """List canonical basin water objects without requiring numeric evidence."""
    text = " ".join(str(question or "").casefold().split())
    if not any(marker in text for marker in ("какие", "перечис", "список", "что есть", "покажи")):
        return None
    requested: list[tuple[str, str]] = []
    if any(marker in text for marker in ("реки", "рек в", "river")):
        requested.append(("river", "Реки"))
    if any(marker in text for marker in ("озера", "озёра", "lake")):
        requested.append(("lake", "Озёра"))
    if any(marker in text for marker in ("водохранилищ", "reservoir")):
        requested.append(("reservoir", "Водохранилища"))
    if not requested:
        if any(marker in text for marker in ("водные объекты", "водных объектов", "water objects")):
            requested = [("river", "Реки"), ("lake", "Озёра"), ("reservoir", "Водохранилища")]
    if not requested:
        return None
    types = ", ".join(f"'{entity_type}'" for entity_type, _ in requested)
    sql = f"""
        SELECT entity_type, canonical_name, status, scope_name
        FROM vw_hydro_scope_entities
        WHERE entity_type IN ({types})
        ORDER BY entity_type, canonical_name
    """.strip()
    try:
        result = run_readonly_sql(sql, limit=250)
    except Exception as exc:
        return {
            "report": "# Фактический ответ\n\nНе удалось прочитать бассейновый реестр водных объектов.\n\n"
                      f"# Технические детали\n\nОшибка DWH: {type(exc).__name__}.",
            "decision_state": "PARTIAL", "demand": {"intent": "RESOURCE_INVENTORY", "need_dwh": True},
            "evidence": {"dwh": {"sql_results": [], "sql_failures": [{"error_type": type(exc).__name__}]}},
            "metadata": {"retrieval": "deterministic_water_object_inventory", "synthesis_skipped": True,
                         "llm_usage": "none_deterministic_path"},
        }
    rows = result.get("rows") or []
    lines = ["# Фактический ответ", "", "## Водные объекты Иле–Балхашского бассейна", ""]
    total = 0
    for entity_type, heading in requested:
        selected = [row for row in rows if row.get("entity_type") == entity_type]
        total += len(selected)
        lines += [f"### {heading} — {len(selected)}", ""]
        lines.extend(f"- {row.get('canonical_name') or 'Без названия'}" for row in selected)
        lines.append("")
    lines += [
        "# Технические детали", "", "## Достаточность", "",
        f"Показано **{total} канонических объектов** запрошенных типов из активной бассейновой проекции. "
        "Для инвентарного вопроса числовые наблюдения, корреляция и причинный анализ не требуются.",
        "", "## Источник", "",
        "PostgreSQL DWH: `vw_hydro_scope_entities`; membership задаётся `bridge_hydro_scope_entity`.",
    ]
    requirements = [
        {"requirement_id": "WATER_RESOURCE_DATA", "evidence_type": "WATER_RESOURCE_DATA",
         "status": "SATISFIED" if rows else "MISSING",
         "evidence_ids": ["water_object_inventory"] if rows else [],
         "reason": "canonical entities in the active basin scope"},
        {"requirement_id": "PROVENANCE", "evidence_type": "PROVENANCE",
         "status": "SATISFIED", "evidence_ids": ["water_object_inventory"],
         "reason": "named DWH scope projection"},
    ]
    decision = "ANSWER" if rows else "PARTIAL"
    return {
        "report": "\n".join(lines), "decision_state": decision,
        "demand": {"intent": "RESOURCE_INVENTORY", "semantic_intents": ["RESOURCE_INVENTORY"],
                   "need_dwh": True, "need_graph": False},
        "evidence": {"dwh": {"sql_results": [{"name": "water_object_inventory", "result": result}],
                              "sql_failures": []},
                     "adaptive_evidence": {"query_intent": "RESOURCE_INVENTORY",
                       "requirements": requirements,
                       "coverage": {"requirements": requirements, "decision": decision,
                                    "missing_mandatory": ([] if rows else ["WATER_RESOURCE_DATA"])}}},
        "metadata": {"retrieval": "deterministic_water_object_inventory", "synthesis_skipped": True,
                     "llm_usage": "none_deterministic_path"},
    }


def _hydropost_inventory_summary(question: str) -> dict[str, Any] | None:
    """List basin hydroposts with actual observation coverage."""
    text = " ".join(str(question or "").casefold().split())
    if not any(marker in text for marker in ("гидропост", "гидрологическ станц", "hydropost")):
        return None
    if not any(marker in text for marker in ("какие", "перечис", "список", "покажи", "что есть")):
        return None
    sql = """
        SELECT station_name, water_object_name, basin, latitude, longitude,
               COUNT(*) FILTER (WHERE value_numeric IS NOT NULL OR NULLIF(value_text, '') IS NOT NULL)
                   AS observation_count,
               COUNT(DISTINCT parameter_name) AS parameter_count,
               MIN(observation_date) AS period_start,
               MAX(observation_date) AS period_end
        FROM vw_hydropost_observations
        GROUP BY station_name, water_object_name, basin, latitude, longitude
        ORDER BY station_name
    """.strip()
    try:
        result = run_readonly_sql(sql, limit=150)
    except Exception:
        return None
    rows = result.get("rows") or []
    with_coordinates = sum(row.get("latitude") is not None and row.get("longitude") is not None for row in rows)
    with_observations = sum(int(row.get("observation_count") or 0) > 0 for row in rows)
    lines = [
        "# Фактический ответ", "", "## Гидропосты Иле–Балхашского бассейна", "",
        f"Найдено **{len(rows)} гидропостов**: у **{with_observations}** есть наблюдения, "
        f"у **{with_coordinates}** подтверждены координаты.", "",
    ]
    for row in rows:
        coordinates = (
            f"; координаты {row['latitude']}, {row['longitude']}"
            if row.get("latitude") is not None and row.get("longitude") is not None else
            "; координаты не подтверждены"
        )
        lines.append(
            f"- **{row.get('station_name') or 'Без названия'}** — "
            f"{row.get('water_object_name') or 'водный объект не указан'}; "
            f"{row.get('observation_count')} наблюдений, {row.get('parameter_count')} параметров; "
            f"{row.get('period_start')} — {row.get('period_end')}{coordinates}."
        )
    lines += [
        "", "# Технические детали", "", "## Источник и достаточность", "",
        "PostgreSQL DWH: `vw_hydropost_observations`. Список сгруппирован по каноническому посту; "
        "число наблюдений считает только непустые numeric/text measurements.",
    ]
    return {
        "report": "\n".join(lines), "decision_state": "ANSWER" if rows else "PARTIAL",
        "demand": {"intent": "RESOURCE_INVENTORY", "semantic_intents": ["RESOURCE_INVENTORY"],
                   "need_dwh": True, "need_graph": False},
        "evidence": {"dwh": {"sql_results": [{"name": "hydropost_inventory", "result": result}],
                              "sql_failures": []}},
        "metadata": {"retrieval": "deterministic_hydropost_inventory", "synthesis_skipped": True,
                     "llm_usage": "none_deterministic_path"},
    }


def _dataset_analysis_summary(question: str) -> dict[str, Any] | None:
    """Return a deterministic platform-dataset profile instead of raw sample rows."""
    text = " ".join(str(question or "").casefold().split())
    if not any(marker in text for marker in (
        "анализ датасет", "проанализируй датасет", "анализ набора данных",
        "анализ данных платформ", "dataset analysis", "analyze dataset",
    )):
        return None
    from .profiler import observation_stats, platform_snapshot

    snapshot = platform_snapshot()
    observations = observation_stats()
    dwh = snapshot.get("dwh") or {}
    graph = snapshot.get("graph") or {}
    counts = dwh.get("counts") or {}
    view_counts = dwh.get("view_counts") or {}
    params = observations.get("hydropost_parameters") or {}
    total_table_rows = sum(value for value in counts.values() if isinstance(value, int))
    entity_count = counts.get("dim_entity")
    source_count = counts.get("dim_source")
    document_count = counts.get("dim_document")
    observation_count = observations.get("fact_observation")
    station_count = observations.get("hydrological_stations")
    parameter_count = observations.get("parameters")
    lines = [
        "# Фактический ответ", "", "## Анализ текущего датасета AI-Su", "",
        f"DWH содержит **{dwh.get('tables')} таблиц**, **{dwh.get('views')} представлений** и "
        f"примерно **{total_table_rows} строк в физических таблицах**.",
        f"Канонические сущности: **{entity_count}**; источники: **{source_count}**; "
        f"документы: **{document_count}**; наблюдения: **{observation_count}**.",
        f"Гидропосты: **{station_count}**; параметры: **{parameter_count}**.", "",
        "## Гидрологические наблюдения", "",
    ]
    if params:
        lines.extend(f"- **{name}**: {count} записей." for name, count in sorted(params.items()))
    else:
        lines.append("- Параметрическое покрытие получить не удалось.")
    lines += [
        "", "## Прикладные слои", "",
        f"- Бассейновые сущности: {view_counts.get('vw_hydro_scope_entities')} строк.",
        f"- Бассейновые наблюдения: {view_counts.get('vw_hydro_scope_observations')} строк.",
        f"- Реестр выработки ГЭС: {view_counts.get('vw_hydropower_generation_registry')} строк.",
        f"- HPP–hydrology bridge: {counts.get('bridge_hpp_hydrology_station')} связей.",
        f"- Semantic triples: {graph.get('semantic_triples')}; provenance triples: "
        f"{graph.get('provenance_triples')}; всего: {graph.get('knowledge_triples_total')}.",
        "", "## Оценка пригодности", "",
        "Датасет пригоден для инвентарных, топологических и описательных гидрологических запросов. "
        "Статистические выводы о влиянии ГЭС ограничены временным пересечением: наличие сущностей и "
        "топологии не заменяет сопоставимые ряды выработки и расхода.",
        "", "# Технические детали", "", "## Ограничения", "",
        "Сумма строк физических таблиц не равна числу уникальных фактов: dimensions, bridges, facts и provenance "
        "имеют разные гранулярности. Строки views не прибавляются к physical-row total. "
        "Отсутствующие периоды считаются coverage gaps, а не нулевыми значениями.",
        "", "## Источники", "",
        "Live PostgreSQL schema/counts, `vw_hydropost_observations`, GraphDB semantic/provenance named graphs.",
    ]
    status_ok = dwh.get("status") == "ok" and graph.get("status") == "ok"
    return {
        "report": "\n".join(lines), "decision_state": "ANSWER" if status_ok else "PARTIAL",
        "demand": {"intent": "DATASET_ANALYSIS", "semantic_intents": ["DATASET_ANALYSIS"],
                   "need_dwh": True, "need_graph": True},
        "evidence": {"dataset_profile": {"platform_snapshot": snapshot,
                                         "observation_stats": observations}},
        "metadata": {"retrieval": "deterministic_dataset_profile", "synthesis_skipped": True,
                     "llm_usage": "none_deterministic_path"},
    }


def _ili_discharge_dynamics_summary(question: str) -> dict[str, Any] | None:
    """Compute a bounded monthly discharge summary for the Ili river."""
    text = " ".join(str(question or "").casefold().split())
    if not ("расход" in text and any(marker in text for marker in (
        "динамик", "по месяц", "тренд", "как менял", "как изменял", "изменение",
    ))):
        return None
    if not any(marker in text for marker in (
        "реки или", "реке или", "река или", "в или", "по или", "р. или", "ili",
    )):
        return None
    years = [int(value) for value in re.findall(r"\b20\d{2}\b", text)]
    start_year, end_year = (min(years), max(years)) if years else (2024, 2026)
    sql = f"""
        SELECT DATE_TRUNC('month', observation_date)::date AS month_start,
               unit, COUNT(*) FILTER (WHERE value_numeric IS NOT NULL) AS observation_count,
               COUNT(DISTINCT entity_id) AS station_count,
               AVG(value_numeric) AS average_discharge,
               MIN(value_numeric) AS minimum_discharge,
               MAX(value_numeric) AS maximum_discharge
        FROM vw_hydropost_observations
        WHERE observation_date >= DATE '{start_year}-01-01'
          AND observation_date < DATE '{end_year + 1}-01-01'
          AND parameter_name = 'discharge'
          AND LOWER(water_object_name) IN ('иле', 'или', 'іле', 'ili')
        GROUP BY DATE_TRUNC('month', observation_date), unit
        ORDER BY month_start
    """.strip()
    try:
        result = run_readonly_sql(sql, limit=60)
    except Exception as exc:
        return None
    rows = result.get("rows") or []
    period_label = str(start_year) if start_year == end_year else f"{start_year}–{end_year}"
    lines = ["# Фактический ответ", "", f"## Динамика расхода реки Иле за {period_label}", ""]
    if not rows:
        lines.append("В выбранном периоде числовые наблюдения расхода по постам реки Иле не найдены.")
    for row in rows:
        average = round(float(row["average_discharge"]), 2) if row.get("average_discharge") is not None else "—"
        lines.append(
            f"- **{row.get('month_start')}**: среднее {average} {row.get('unit') or ''}; "
            f"диапазон {row.get('minimum_discharge')}–{row.get('maximum_discharge')}; "
            f"{row.get('observation_count')} наблюдений, {row.get('station_count')} постов."
        )
    expected_months = (end_year - start_year + 1) * 12
    complete = len({str(row.get("month_start"))[:7] for row in rows}) == expected_months
    lines += ["", "## Вывод", "",
              ("Помесячное покрытие периода полное." if complete else
               f"Доступно {len(rows)} из {expected_months} ожидаемых месячных срезов; динамика описывает только имеющееся покрытие."),
              "", "# Технические детали", "", "## Источник и ограничения", "",
              "PostgreSQL DWH: `vw_hydropost_observations`; только `parameter_name=discharge` и канонические варианты названия Иле. "
              "Средние объединяют доступные посты и не являются расходом в одной фиксированной створной точке."]
    decision = "ANSWER" if complete and rows else "PARTIAL"
    return {"report": "\n".join(lines), "decision_state": decision,
            "demand": {"intent": "TEMPORAL_ANALYSIS", "semantic_intents": ["TEMPORAL_ANALYSIS"],
                       "need_dwh": True, "need_graph": False,
                       "time_constraints": {"start": f"{start_year}-01-01", "end": f"{end_year}-12-31"}},
            "evidence": {"dwh": {"sql_results": [{"name": "ili_monthly_discharge", "result": result}],
                                 "sql_failures": []}},
            "metadata": {"retrieval": "deterministic_ili_discharge_dynamics", "synthesis_skipped": True,
                         "llm_usage": "none_deterministic_path"}}


def _water_resources_overview_summary(question: str) -> dict[str, Any] | None:
    """Return a stable basin overview without turning it into an impact answer."""
    classification = classify_semantic_intent(question)
    if classification["intent"] not in {"DOMAIN_OVERVIEW", "WATER_BALANCE"}:
        return None
    queries = [
        ("water_entity_inventory", "Count canonical basin entities by type", """
            SELECT entity_type, COUNT(DISTINCT entity_id) AS entity_count
            FROM vw_hydro_scope_entities
            GROUP BY entity_type
            ORDER BY entity_type
        """),
        ("hydrology_coverage", "Summarize hydropost observations", """
            SELECT COUNT(*) FILTER (
                       WHERE value_numeric IS NOT NULL OR NULLIF(value_text, '') IS NOT NULL
                   ) AS observation_count,
                   COUNT(DISTINCT entity_id) AS station_count,
                   COUNT(DISTINCT parameter_name) AS parameter_count,
                   MIN(observation_date) AS period_start,
                   MAX(observation_date) AS period_end
            FROM vw_hydropost_observations
        """),
        ("hydrology_parameters", "Summarize parameter-level observation coverage", """
            SELECT parameter_name, unit,
                   COUNT(*) FILTER (
                       WHERE value_numeric IS NOT NULL OR NULLIF(value_text, '') IS NOT NULL
                   ) AS observation_count,
                   COUNT(DISTINCT entity_id) AS station_count,
                   MIN(observation_date) AS period_start,
                   MAX(observation_date) AS period_end
            FROM vw_hydropost_observations
            GROUP BY parameter_name, unit
            ORDER BY observation_count DESC, parameter_name
        """),
    ]
    results = []
    failures = []
    for name, purpose, sql in queries:
        try:
            results.append({"name": name, "purpose": purpose,
                            "result": run_readonly_sql(sql.strip(), limit=120)})
        except Exception as exc:
            failures.append({"name": name, "error_type": type(exc).__name__})
    if failures or len(results) != len(queries):
        return None
    values = {item["name"]: item["result"]["rows"] for item in results}
    inventory = values["water_entity_inventory"]
    coverage = values["hydrology_coverage"][0]
    parameters = values["hydrology_parameters"]
    entity_labels = {
        "country": "страны", "hydrological_station": "гидропосты",
        "hydropower_plant": "ГЭС", "lake": "озёра", "organization": "организации",
        "region": "регионы", "reservoir": "водохранилища", "river": "реки",
        "settlement": "населённые пункты",
    }
    entity_text = ", ".join(
        f"{entity_labels.get(str(row['entity_type']), str(row['entity_type']))}: {row['entity_count']}"
        for row in inventory
    ) or "нет строк"
    parameter_text = ", ".join(
        f"{row['parameter_name']} — {row['observation_count']} измерений на {row['station_count']} постах"
        for row in parameters
    ) or "нет строк"
    balance = classification["intent"] == "WATER_BALANCE"
    lines = [
        "# Водные ресурсы Иле–Балхашского бассейна", "",
        f"В текущей бассейновой проекции гидропостов с наблюдениями: **{coverage['station_count']}**, "
        f"**{coverage['observation_count']} валидных измерений** и "
        f"**{coverage['parameter_count']} типов параметров** за "
        f"{coverage['period_start']} — {coverage['period_end']}.", "",
        "## Объекты", "", entity_text + ".", "",
        "## Наблюдаемые параметры", "", parameter_text + ".",
    ]
    decision = "ANSWER"
    missing = []
    requirement_rows = [
        {"requirement_id": "WATER_RESOURCE_DATA", "evidence_type": "WATER_RESOURCE_DATA",
         "status": "SATISFIED", "evidence_ids": ["water_entity_inventory"],
         "reason": "canonical basin entity inventory aggregated"},
        {"requirement_id": "HYDROLOGY_DATA", "evidence_type": "HYDROLOGY_DATA",
         "status": "SATISFIED", "evidence_ids": ["hydrology_coverage", "hydrology_parameters"],
         "reason": "station, parameter and temporal coverage aggregated"},
        {"requirement_id": "PROVENANCE", "evidence_type": "PROVENANCE",
         "status": "SATISFIED", "evidence_ids": [item["name"] for item in results],
         "reason": "named basin-scoped DWH projections"},
    ]
    if balance:
        decision = "PARTIAL"
        missing = ["FULL_WATER_BALANCE"]
        requirement_rows.append({
            "requirement_id": "FULL_WATER_BALANCE", "evidence_type": "FULL_WATER_BALANCE",
            "status": "MISSING", "evidence_ids": [],
            "reason": "this retrieval has no complete aligned precipitation/inflow/outflow/evaporation/withdrawal/storage-change set",
        })
        lines += [
            "", "## Водный баланс", "",
            "Гидрологический обзор доступен, но полный водный баланс по текущему evidence bundle "
            "не рассчитывается: не получен единый временно согласованный набор осадков, притока, "
            "стока, испарения, водозабора и изменения запасов. Это означает **неполноту текущего "
            "аналитического evidence**, а не автоматическое отсутствие каждой категории во всей платформе.",
        ]
    else:
        lines += [
            "", "## Ограничение", "",
            "Это обзор состава и покрытия данных. Он не является расчётом полного водного баланса "
            "и не доказывает влияние отдельных ГЭС.",
        ]
    demand = {**classification, "need_dwh": True, "need_graph": False,
              "subtasks": decompose_semantic_query(question, classification)}
    return {
        "report": "\n".join(lines), "decision_state": decision, "demand": demand,
        "evidence": {"dwh": {"sql_results": results, "sql_failures": []},
                     "adaptive_evidence": {"query_intent": classification["intent"],
                         "semantic_intents": classification["semantic_intents"],
                         "subtasks": demand["subtasks"],
                         "requirements": requirement_rows,
                         "evidence_items": [
                             {"evidence_id": item["name"], "store": "dwh",
                              "evidence_type": "WATER_RESOURCE_DATA"} for item in results
                         ],
                         "coverage": {"requirements": requirement_rows, "decision": decision,
                                      "missing_mandatory": missing},
                         "consistency_checks": {"status": "PASS",
                                                "graph_rows_used_as_domain_count": False}}},
        "metadata": {"retrieval": "deterministic_water_resources_overview",
                     "retrieval_status": "COMPLETED", "synthesis_skipped": True,
                     "llm_usage": "none_deterministic_path"},
    }


def _ili_station_ranking_summary(question: str) -> dict[str, Any] | None:
    """Discover/rank Ili hydroposts with a stable, query-dependent DWH/KG path."""
    normalized = " ".join(str(question or "").casefold().split())
    station = any(value in normalized for value in (
        "гидропост", "гидрологическ станц", "hydropost", "hydrological station",
    ))
    ili = any(value in normalized for value in (
        "реке или", "река или", "реке иле", "река иле", "ili river",
    ))
    ranking = any(value in normalized for value in (
        "наибольш", "максим", "самый полн", "most observations", "highest number", "best coverage",
    ))
    if not (station and ili):
        return None

    years = [int(value) for value in re.findall(r"\b20\d{2}\b", normalized)]
    period_start = min(years) if years else None
    period_end = max(years) if years else None
    date_filter = ""
    period_label = "за весь доступный период"
    time_constraints = {"start": None, "end": None}
    if period_start is not None and period_end is not None:
        date_filter = (
            f"observation_date >= DATE '{period_start}-01-01' AND "
            f"observation_date < DATE '{period_end + 1}-01-01' AND "
        )
        period_label = f"за {period_start}–{period_end} годы"
        time_constraints = {
            "start": f"{period_start}-01-01", "end": f"{period_end}-12-31",
        }

    sql = f"""
        SELECT entity_id, post_code, station_name, water_object_name, basin,
               latitude, longitude,
               COUNT(*) FILTER (
                   WHERE value_numeric IS NOT NULL OR NULLIF(value_text, '') IS NOT NULL
               ) AS observation_count,
               COUNT(*) AS total_measurement_rows,
               COUNT(DISTINCT observation_date) FILTER (
                   WHERE value_numeric IS NOT NULL OR NULLIF(value_text, '') IS NOT NULL
               )
                   AS distinct_observation_days,
               COUNT(DISTINCT parameter_name) AS parameter_count,
               ARRAY_AGG(DISTINCT parameter_name ORDER BY parameter_name) AS parameters,
               MIN(observation_date) AS first_observation_date,
               MAX(observation_date) AS last_observation_date
        FROM vw_hydropost_observations
        WHERE {date_filter}LOWER(water_object_name) IN ('иле', 'или', 'іле', 'ili')
        GROUP BY entity_id, post_code, station_name, water_object_name, basin,
                 latitude, longitude
        ORDER BY observation_count DESC, distinct_observation_days DESC, station_name
    """.strip()
    classification = classify_semantic_intent(question)
    demand = {
        **classification,
        "need_dwh": True,
        "need_graph": True,
        "time_constraints": time_constraints,
        "subtasks": decompose_semantic_query(question, classification),
        "ranking_metric": "COUNT(non-null numeric or text measurement rows)" if ranking else None,
    }
    try:
        dwh_result = run_readonly_sql(sql, limit=120)
    except Exception as exc:
        return {
            "report": (
                "# Гидропосты реки Иле\n\nНе удалось получить числовые ряды по постам из DWH. "
                "Это техническая ошибка запроса, а не доказательство отсутствия данных; "
                "поэтому корректный рейтинг сейчас не сформирован."
            ),
            "decision_state": DecisionState.PARTIAL.value,
            "demand": demand,
            "evidence": {"dwh": {"sql_results": [], "sql_failures": [{"error_type": type(exc).__name__}]}},
            "metadata": {"retrieval": "deterministic_station_discovery", "retrieval_status": "QUERY_FAILED",
                         "synthesis_skipped": True},
        }
    rows = dwh_result.get("rows") or []
    if not rows:
        return {
            "report": (
                f"# Гидропосты реки Иле\n\nВ бассейновой проекции DWH не найдено наблюдений {period_label}. "
                "Это результат специализированного фильтра по реке и периоду, а не утверждение "
                "об отсутствии гидропостов во всей платформе."
            ),
            "decision_state": DecisionState.PARTIAL.value,
            "demand": demand,
            "evidence": {"dwh": {"sql_results": [{"name": "ili_station_ranking", "result": dwh_result}]}},
            "metadata": {"retrieval": "deterministic_station_discovery", "retrieval_status": "NO_DATA",
                         "synthesis_skipped": True},
        }

    top = rows[0]
    iri = f"https://aiforenergy.kz/id/entity/{top['entity_id']}"
    graph_result = None
    graph_error = None
    try:
        graph_result = graph_neighborhood(iri, limit=120, include_provenance=True)
    except Exception as exc:
        graph_error = type(exc).__name__
    graph_rows = (graph_result or {}).get("rows") or []
    located_on = next((
        row.get("object") for row in graph_rows
        if str(row.get("predicate") or "").rsplit("/", 1)[-1].casefold() == "locatedon"
    ), None)
    parameters = ", ".join(str(value) for value in (top.get("parameters") or [])) or "не указаны"
    leader_sentence = (
        f" Больше всего валидных измерений у поста **{top.get('station_name')}**: "
        f"**{top.get('observation_count')}** строк измерений за "
        f"**{top.get('distinct_observation_days')}** уникальных дат."
        if ranking else ""
    )
    lines = [
        "# Гидропосты реки Иле", "",
        f"На реке Иле найдено **{len(rows)} гидропостов** {period_label}.{leader_sentence}", "",
        "| Место | Гидропост | Валидных измерений | Дней наблюдений | Параметров | Период | Координаты |",
        "|---:|---|---:|---:|---:|---|---|",
    ]
    for index, row in enumerate(rows, 1):
        coordinates = (
            f"{row.get('latitude')}, {row.get('longitude')}"
            if row.get("latitude") is not None and row.get("longitude") is not None
            else "нет source coordinates"
        )
        lines.append(
            f"| {index} | {row.get('station_name')} | {row.get('observation_count')} | "
            f"{row.get('distinct_observation_days')} | {row.get('parameter_count')} | "
            f"{row.get('first_observation_date')} — "
            f"{row.get('last_observation_date')} | {coordinates} |"
        )
    if ranking or "ENTITY_SUMMARY" in classification["semantic_intents"]:
        lines += ["", "## Основная информация о выбранном посте", "",
        f"- **{top.get('station_name')}**, код поста: {top.get('post_code')}.",
        f"- Водный объект: **{top.get('water_object_name')}**; scope: {top.get('basin')}.",
        f"- **{top.get('observation_count')}** валидных строк измерений, "
        f"**{top.get('distinct_observation_days')}** уникальных дат; период "
        f"{top.get('first_observation_date')} — {top.get('last_observation_date')}.",
        f"- Параметры ({top.get('parameter_count')}): {parameters}.",
        f"- Координаты: {top.get('latitude')}, {top.get('longitude')} (source-backed).",
        "- Связь поста с рекой Иле подтверждена Knowledge Graph." if located_on else
        "- Пост найден в DWH по водному объекту Иле; дополнительная KG-связь в этом запуске не получена.",
        "", "## Источники и ограничение", "",
        "- Числа, даты и metadata: бассейновая проекция наблюдений PostgreSQL DWH.",
        "- Типизация и связь с рекой: source-backed Knowledge Graph relation, если она доступна.",
        "- Метрика рейтинга — число строк с непустым числовым или текстовым измерением; отдельно показаны уникальные даты, "
        "поэтому многопараметрические измерения не скрыты.",
    ]
        if period_end == 2026:
            lines.append("- 2026 год неполный; конечная дата — максимум фактически загруженных наблюдений.")
    requirement_rows = []
    requirement_specs = [
        ("RIVER_ENTITY", "river identity resolved by scoped water-object name"),
        ("STATION_MEMBERSHIP", "stations selected only from the requested river"),
        ("OBSERVATION_COUNTS", "valid measurement rows and distinct dates aggregated"),
        ("STATION_METADATA", "station metadata and parameter coverage returned"),
        ("PROVENANCE", "named DWH projection and optional KG neighborhood retained"),
    ]
    if period_start is not None:
        requirement_specs.insert(3, ("TEMPORAL_FILTER", "requested inclusive year range applied"))
    for kind, reason in requirement_specs:
        requirement_rows.append({"requirement_id": kind, "evidence_type": kind, "status": "SATISFIED",
                                 "evidence_ids": ["dwh-ili-stations"], "reason": reason})
    graph_payload = {
        "search_results": [], "sparql_results": [],
        "neighborhoods": [graph_result] if graph_result else [],
    }
    if graph_error:
        graph_payload["errors"] = [{"error_type": graph_error}]
    return {
        "report": "\n".join(lines), "decision_state": DecisionState.ANSWER.value,
        "demand": demand,
        "evidence": {
            "dwh": {"sql_results": [{"name": "ili_station_ranking",
                     "purpose": f"Discover Ili hydroposts and aggregate valid observations {period_label}",
                     "result": dwh_result}], "sql_failures": []},
            "graph": graph_payload,
            "adaptive_evidence": {"query_intent": demand["intent"],
                "semantic_intents": demand["semantic_intents"], "subtasks": demand["subtasks"],
                "evidence_items": [{"evidence_id": "dwh-ili-stations", "store": "dwh",
                                    "evidence_type": "OBSERVATION_COUNTS"}],
                "requirements": requirement_rows, "coverage": {
                "requirements": requirement_rows, "decision": "ANSWER", "missing_mandatory": [],
            }, "consistency_checks": {"status": "PASS", "domain_count_basis": "DWH aggregation",
                                       "graph_rows_used_as_domain_count": False}},
        },
        "metadata": {"retrieval": "deterministic_station_discovery", "retrieval_status": "COMPLETED",
                     "synthesis_skipped": True,
                     "llm_usage": "none_deterministic_path", "graph_relation_confirmed": bool(located_on)},
    }


def _hpp_hydrology_gap_summary(question: str) -> dict[str, Any] | None:
    """Deterministic coverage audit for the recurring HPP/hydrology gap query."""
    normalized = " ".join(str(question or "").casefold().split())
    if not (
        "гэс" in normalized
        and any(value in normalized for value in ("гидролог", "вод", "water"))
        and any(value in normalized for value in ("не хватает", "недоста", "пробел", "полнот", "gap", "missing"))
    ):
        return None

    queries = [
        ("hpp_hydrology_closure", "Summarize canonical HPP hydrology and generation coverage", """
            SELECT COUNT(*) AS hpp_count,
                   COUNT(*) FILTER (WHERE related_station_count > 0) AS hpp_with_station_links,
                   SUM(related_station_count) AS related_station_links,
                   COUNT(*) FILTER (WHERE stations_with_2024_plus_observations > 0) AS hpp_with_2024_plus_hydrology,
                   COUNT(*) FILTER (WHERE has_quarterly_generation_2024_plus) AS hpp_with_quarterly_generation_2024_plus,
                   COUNT(*) FILTER (WHERE has_annual_generation_2024_plus) AS hpp_with_annual_generation_2024_plus,
                   MIN(hydrology_period_start) AS hydrology_start,
                   MAX(hydrology_period_end) AS hydrology_end
            FROM vw_hpp_hydrology_closure
        """),
        ("hpp_station_bridge", "Count explicit source-backed HPP/station/river links", """
            SELECT COUNT(*) AS bridge_row_count,
                   COUNT(DISTINCT hpp_entity_id) AS linked_hpp_count,
                   COUNT(DISTINCT station_entity_id) AS linked_station_count,
                   COUNT(DISTINCT river_entity_id) AS linked_river_count
            FROM bridge_hpp_hydrology_station
        """),
        ("generation_coverage", "Summarize available generation facts and unit provenance", """
            SELECT COUNT(*) AS generation_row_count,
                   COUNT(DISTINCT station_entity_id) AS generation_hpp_count,
                   MIN(year) AS first_year, MAX(year) AS last_year,
                   COUNT(*) FILTER (WHERE year >= 2024) AS generation_rows_2024_plus,
                   COUNT(*) FILTER (WHERE generation_unit IS NOT NULL) AS rows_with_source_backed_unit
            FROM vw_hydropower_generation_registry
        """),
        ("hydrology_coverage", "Measure HPP-linked daily hydrology coverage", """
            SELECT COUNT(*) AS hydrology_row_count,
                   COUNT(DISTINCT hpp_entity_id) AS hydrology_hpp_count,
                   COUNT(DISTINCT station_entity_id) AS hydrology_station_count,
                   COUNT(DISTINCT river_entity_id) AS hydrology_river_count,
                   COUNT(DISTINCT parameter_id) AS hydrology_parameter_count,
                   MIN(observation_date) AS hydrology_start,
                   MAX(observation_date) AS hydrology_end
            FROM vw_hpp_hydrology_daily
        """),
        ("temporal_overlap", "Measure exact-quarter generation and hydrology overlap", """
            SELECT COUNT(*) AS quarterly_row_count,
                   COUNT(DISTINCT hpp_entity_id) AS quarterly_hpp_count,
                   COUNT(*) FILTER (
                       WHERE meets_coverage_threshold AND generation_value IS NOT NULL
                   ) AS valid_paired_quarter_rows,
                   MIN(quarter_start) FILTER (WHERE generation_value IS NOT NULL) AS overlap_start,
                   MAX(quarter_start) FILTER (WHERE generation_value IS NOT NULL) AS overlap_end
            FROM vw_hpp_hydrology_quarterly
        """),
        ("lag_feature_coverage", "Measure exact previous-quarter feature availability", """
            SELECT COUNT(*) AS feature_row_count,
                   COUNT(*) FILTER (WHERE exact_previous_quarter_available) AS exact_lag_row_count
            FROM vw_hpp_hydrology_quarterly_features
        """),
        ("association_coverage", "Check whether valid paired generation/hydrology associations exist", """
            SELECT COUNT(*) AS association_row_count,
                   COUNT(*) FILTER (
                       WHERE pearson_correlation IS NOT NULL AND paired_quarter_count >= 4
                   ) AS valid_association_count,
                   MAX(paired_quarter_count) AS maximum_paired_quarters
            FROM vw_hpp_hydrology_quarterly_association
        """),
    ]
    sql_results = []
    sql_failures = []
    for name, purpose, sql in queries:
        try:
            sql_results.append({"name": name, "purpose": purpose,
                                "result": run_readonly_sql(sql.strip(), limit=20)})
        except Exception as exc:
            sql_failures.append({"name": name, "purpose": purpose,
                                 "error_type": type(exc).__name__})
    if sql_failures or len(sql_results) != len(queries):
        return None
    values = {item["name"]: item["result"]["rows"][0] for item in sql_results}
    closure = values["hpp_hydrology_closure"]
    bridge = values["hpp_station_bridge"]
    generation = values["generation_coverage"]
    hydrology = values["hydrology_coverage"]
    overlap = values["temporal_overlap"]
    features = values["lag_feature_coverage"]
    association = values["association_coverage"]
    overlap_period = (
        f"{overlap['overlap_start']} — {overlap['overlap_end']}"
        if overlap.get("overlap_start") and overlap.get("overlap_end")
        else "не установлен"
    )
    lines = [
        "# Полнота связи ГЭС и гидрологии", "",
        "Данные позволяют описать часть топологии и покрытия, но **не позволяют вычислить, "
        "сколько воды ГЭС расходует на единицу выработки или причинный гидрологический след**.", "",
        "## Что уже есть", "",
        f"- Канонических ГЭС в closure-view: **{closure['hpp_count']}**.",
        f"- Явные source-backed HPP–station связи: **{bridge['bridge_row_count']}** строк для "
        f"**{bridge['linked_hpp_count']} ГЭС**, **{bridge['linked_station_count']} гидропостов** и "
        f"**{bridge['linked_river_count']} рек**.",
        f"- ГЭС с наблюдениями гидрологии за 2024+: **{closure['hpp_with_2024_plus_hydrology']}**; "
        f"период наблюдений: {closure['hydrology_start']} — {closure['hydrology_end']}.",
        f"- HPP-linked daily hydrology: **{hydrology['hydrology_row_count']}** строк для "
        f"**{hydrology['hydrology_hpp_count']} ГЭС** и **{hydrology['hydrology_station_count']} гидропостов**, "
        f"{hydrology['hydrology_start']} — {hydrology['hydrology_end']}.",
        f"- Квартальные generation-факты: **{generation['generation_row_count']}** строк для "
        f"**{generation['generation_hpp_count']} ГЭС**, годы {generation['first_year']}–{generation['last_year']}.",
        f"- Closure также фиксирует annual generation 2024+ для **{closure['hpp_with_annual_generation_2024_plus']} ГЭС** "
        f"и quarterly generation 2024+ для **{closure['hpp_with_quarterly_generation_2024_plus']} ГЭС**.",
        f"- Точно сопоставленных по кварталу hydrology/generation строк с достаточным hydrology coverage: "
        f"**{overlap['valid_paired_quarter_rows']}**; период overlap: {overlap_period}.",
        f"- Lag-feature строки: **{features['feature_row_count']}**, из них с точным предыдущим кварталом: "
        f"**{features['exact_lag_row_count']}**.",
        f"- Строк association-view: **{association['association_row_count']}**; валидных association "
        f"с ненулевой корреляцией и минимум четырьмя парами: **{association['valid_association_count']}**.",
        "", "## Чего не хватает", "",
        f"1. У **{int(closure['hpp_count']) - int(closure['hpp_with_station_links'])} из {closure['hpp_count']} ГЭС** "
        "нет доказанной связи с гидропостом в closure-layer.",
        "2. В DWH нет source-backed turbine-flow/water-intake показателя, который можно трактовать как "
        "«вода, использованная на выработку».",
        f"3. У generation registry **{generation['rows_with_source_backed_unit']} строк с подтверждённой единицей**; "
        "без единицы нельзя корректно рассчитывать м³/МВт·ч и сопоставлять масштабы.",
        f"4. Валидных временно сопоставленных statistical associations сейчас **{association['valid_association_count']}**; "
        f"максимум paired quarters: {association['maximum_paired_quarters']}.",
        "5. Shared-river relation и гидрологический ряд не являются доказательством причинного воздействия ГЭС; "
        "нужны upstream/downstream пары либо операционные значения, синхронизированные по времени.",
        "", "## Что нужно добавить", "",
        "- source-backed upstream/downstream discharge для конкретных ГЭС с одинаковым временным шагом;",
        "- turbine flow, spill/release, reservoir inflow/outflow и изменение запасов;",
        "- generation с подтверждёнными единицами и точными периодами;",
        "- испарение/осадки/водозаборы и экологический расход для полного водного баланса;",
        "- достаточное число временно сопоставленных пар и отдельный causal design для причинных выводов.",
        "", "## Что уже можно анализировать", "",
        "- инвентарь канонических ГЭС и покрытие source-backed связей ГЭС–река–гидропост;",
        "- фактические гидрологические ряды связанных постов и их временное покрытие;",
        "- наличие generation facts и точный квартальный overlap там, где единицы и coverage достаточны.",
        "", "## Что пока нельзя заключать", "",
        "- нельзя оценить расход воды через турбины на единицу выработки без turbine-flow и подтверждённых единиц;",
        "- нельзя приписывать изменение расхода или уровня работе ГЭС без достаточных пар и дизайна сравнения;",
        "- shared-river topology и корреляция сами по себе не устанавливают причинность.",
        "", "## Источники", "",
        "Бассейновые проекции PostgreSQL DWH: канонический инвентарь ГЭС, доказанные "
        "связи ГЭС–река–гидропост, факты выработки, гидрологические ряды и рассчитанные "
        "квартальные диагностические показатели.",
    ]
    coverage = [
        {"requirement_id": "ENTITY", "evidence_type": "ENTITY", "status": "SATISFIED",
         "evidence_ids": ["hpp_hydrology_closure"], "reason": "canonical HPP coverage counted"},
        {"requirement_id": "TOPOLOGY", "evidence_type": "TOPOLOGY", "status": "PARTIAL",
         "evidence_ids": ["hpp_station_bridge"], "reason": "only part of HPPs have explicit station links"},
        {"requirement_id": "NUMERIC", "evidence_type": "NUMERIC", "status": "PARTIAL",
         "evidence_ids": ["generation_coverage"], "reason": "generation values exist but source-backed units are absent"},
        {"requirement_id": "TEMPORAL", "evidence_type": "TEMPORAL", "status": "PARTIAL",
         "evidence_ids": ["hpp_hydrology_closure"], "reason": "bounded hydrology coverage exists for three HPPs"},
        {"requirement_id": "FULL_WATER_BALANCE", "evidence_type": "FULL_WATER_BALANCE", "status": "MISSING",
         "evidence_ids": [], "reason": "turbine flow, releases, storage change and losses are incomplete"},
        {"requirement_id": "PROVENANCE", "evidence_type": "PROVENANCE", "status": "SATISFIED",
         "evidence_ids": [item["name"] for item in sql_results], "reason": "named basin-scoped DWH projections"},
    ]
    return {
        "report": "\n".join(lines), "decision_state": DecisionState.PARTIAL.value,
        "demand": {**classify_semantic_intent(question), "need_dwh": True, "need_graph": False,
                   "subtasks": decompose_semantic_query(question, classify_semantic_intent(question))},
        "evidence": {"dwh": {"sql_results": sql_results, "sql_failures": []},
                     "adaptive_evidence": {"query_intent": "EVIDENCE_GAP_ANALYSIS",
                         "semantic_intents": ["EVIDENCE_GAP_ANALYSIS", "HPP_HYDROLOGY"],
                         "subtasks": decompose_semantic_query(question, classify_semantic_intent(question)),
                         "evidence_items": [
                             {"evidence_id": item["name"], "store": "dwh", "evidence_type": "COVERAGE_AUDIT"}
                             for item in sql_results
                         ],
                         "requirements": coverage, "coverage": {
                         "requirements": coverage, "decision": "PARTIAL",
                         "missing_mandatory": ["FULL_WATER_BALANCE"],
                     }, "consistency_checks": {
                         "status": "PASS", "domain_count_basis": "canonical DWH aggregation",
                         "graph_rows_used_as_domain_count": False,
                         "generation_rows_present": int(generation["generation_row_count"] or 0) > 0,
                         "null_association_is_success": False,
                     }}},
        "metadata": {"retrieval": "deterministic_hpp_hydrology_gap_assessment",
                     "synthesis_skipped": True, "llm_usage": "none_deterministic_path"},
    }


def _hpp_hydrology_relationship_summary(question: str) -> dict[str, Any] | None:
    """Answer HPP/level-or-discharge relationship questions from analytical views."""
    normalized = " ".join(str(question or "").casefold().split())
    classification = classify_semantic_intent(question)
    if classification["intent"] not in {"RELATIONSHIP", "IMPACT_ANALYSIS", "CAUSAL_ANALYSIS"}:
        return None
    if not any(marker in normalized for marker in ("гэс", "гидроэлектростан", "hpp", "hydropower")):
        return None
    if not any(marker in normalized for marker in (
        "уров", "расход", "гидролог", "water level", "discharge", "hydrology",
    )):
        return None
    parameter = "water_level" if any(marker in normalized for marker in ("уров", "water level")) else "discharge"
    queries = [
        ("topology", "Count source-backed HPP/station relations", """
            SELECT COUNT(*) AS bridge_row_count,
                   COUNT(DISTINCT hpp_entity_id) AS linked_hpp_count,
                   COUNT(DISTINCT station_entity_id) AS linked_station_count,
                   COUNT(DISTINCT river_entity_id) AS linked_river_count
            FROM bridge_hpp_hydrology_station
        """),
        ("hydrology", f"Measure HPP-linked {parameter} observations", f"""
            SELECT COUNT(*) FILTER (
                       WHERE value_numeric IS NOT NULL OR NULLIF(value_text, '') IS NOT NULL
                   ) AS observation_count,
                   COUNT(DISTINCT hpp_entity_id) AS hpp_count,
                   COUNT(DISTINCT station_entity_id) AS station_count,
                   MIN(observation_date) AS period_start,
                   MAX(observation_date) AS period_end
            FROM vw_hpp_hydrology_daily
            WHERE parameter_name = '{parameter}'
        """),
        ("quarterly_overlap", f"Check exact-quarter generation/{parameter} overlap", f"""
            SELECT COUNT(*) FILTER (
                       WHERE meets_coverage_threshold AND generation_value IS NOT NULL
                   ) AS valid_paired_quarter_rows,
                   COUNT(DISTINCT hpp_entity_id) FILTER (
                       WHERE meets_coverage_threshold AND generation_value IS NOT NULL
                   ) AS paired_hpp_count,
                   MIN(quarter_start) FILTER (WHERE generation_value IS NOT NULL) AS overlap_start,
                   MAX(quarter_start) FILTER (WHERE generation_value IS NOT NULL) AS overlap_end
            FROM vw_hpp_hydrology_quarterly
            WHERE parameter_name = '{parameter}'
        """),
        ("association", f"Check valid statistical association for {parameter}", f"""
            SELECT COUNT(*) AS diagnostic_row_count,
                   COUNT(*) FILTER (
                       WHERE pearson_correlation IS NOT NULL AND paired_quarter_count >= 4
                   ) AS valid_association_count,
                   MAX(paired_quarter_count) AS maximum_paired_quarters
            FROM vw_hpp_hydrology_quarterly_association
            WHERE parameter_name = '{parameter}'
        """),
        ("upstream_downstream", "Compare same-day source-backed upstream/downstream discharge", """
            WITH role_daily AS (
              SELECT hpp_entity_id, hpp_name, observation_date, station_role,
                     AVG(value_numeric) AS daily_value
              FROM vw_hpp_hydrology_daily
              WHERE parameter_name = 'discharge'
                AND value_numeric IS NOT NULL
                AND station_role IN ('UPSTREAM', 'DOWNSTREAM')
              GROUP BY hpp_entity_id, hpp_name, observation_date, station_role
            ), paired AS (
              SELECT u.hpp_entity_id, u.hpp_name, u.observation_date,
                     u.daily_value AS upstream_value,
                     d.daily_value AS downstream_value
              FROM role_daily u
              JOIN role_daily d ON d.hpp_entity_id = u.hpp_entity_id
                               AND d.observation_date = u.observation_date
              WHERE u.station_role = 'UPSTREAM' AND d.station_role = 'DOWNSTREAM'
            )
            SELECT COUNT(*) AS comparable_date_count,
                   COUNT(DISTINCT hpp_entity_id) AS comparable_hpp_count,
                   AVG(upstream_value) AS upstream_mean,
                   AVG(downstream_value) AS downstream_mean,
                   AVG(downstream_value - upstream_value) AS mean_difference
            FROM paired
        """),
    ]
    results = []
    failures = []
    for name, purpose, sql in queries:
        try:
            results.append({"name": name, "purpose": purpose,
                            "result": run_readonly_sql(sql.strip(), limit=20)})
        except Exception as exc:
            failures.append({"name": name, "error_type": type(exc).__name__})
    if failures or len(results) != len(queries):
        return None
    values = {item["name"]: item["result"]["rows"][0] for item in results}
    topology = values["topology"]
    hydrology = values["hydrology"]
    overlap = values["quarterly_overlap"]
    association = values["association"]
    paired_roles = values["upstream_downstream"]
    valid_association = int(association.get("valid_association_count") or 0) > 0
    valid_overlap = int(overlap.get("valid_paired_quarter_rows") or 0) > 0
    comparable_roles = int(paired_roles.get("comparable_date_count") or 0) > 0
    impact = classification["intent"] in {"IMPACT_ANALYSIS", "CAUSAL_ANALYSIS"}
    metric_label = "уровня воды" if parameter == "water_level" else "расхода воды"
    if impact:
        if comparable_roles:
            conclusion = (
                f"Для {paired_roles['comparable_hpp_count']} ГЭС найдено "
                f"{paired_roles['comparable_date_count']} сопоставимых дат с доказанными постами выше и ниже. "
                f"Средний расход выше: {round(float(paired_roles['upstream_mean']), 2)} m3/s; "
                f"ниже: {round(float(paired_roles['downstream_mean']), 2)} m3/s; "
                f"средняя разность: {round(float(paired_roles['mean_difference']), 2)} m3/s. "
                "Это описательная upstream/downstream-диагностика, а не доказательство причинного влияния ГЭС."
            )
        else:
            conclusion = (
                f"Топологическая связь ГЭС с гидропостами и наблюдения {metric_label} подтверждены, "
                "но гидрологический импакт ГЭС по текущим данным **не установлен**. "
                "Нет достаточных синхронизированных данных о работе/выработке ГЭС либо "
                "доказанной пары постов выше и ниже по течению для причинного вывода."
            )
    else:
        statistical = (
            "Валидная статистическая ассоциация присутствует, но она не доказывает причинность."
            if valid_association else
            "Статистическая связь не установлена: нет рассчитанной корреляции минимум по четырём сопоставимым кварталам."
        )
        conclusion = (
            f"Подтверждённая источниками топологическая связь между частью ГЭС и гидропостами есть; "
            f"для них доступны наблюдения {metric_label}. {statistical}"
        )
    lines = [
        "# Фактический ответ", "", f"## Связь ГЭС и {metric_label}", "", conclusion, "",
        "## Подтверждённые данные", "",
        f"- Доказанные связи: **{topology['bridge_row_count']}** для **{topology['linked_hpp_count']} ГЭС**, "
        f"**{topology['linked_station_count']} гидропостов** и **{topology['linked_river_count']} рек**.",
        f"- {metric_label.capitalize()}: **{hydrology['observation_count']}** наблюдений на "
        f"**{hydrology['station_count']} постах**, период {hydrology['period_start']} — {hydrology['period_end']}.",
        f"- Валидных пар выработки и гидрологии, сопоставленных по точному кварталу: **{overlap['valid_paired_quarter_rows']}** "
        f"для **{overlap['paired_hpp_count']} ГЭС**.",
        f"- Валидных статистических связей: **{association['valid_association_count']}**; "
        f"максимум парных кварталов: {association['maximum_paired_quarters']}.",
        f"- Сопоставимых дат для доказанной пары постов выше/ниже ГЭС: "
        f"**{paired_roles['comparable_date_count']}** для **{paired_roles['comparable_hpp_count']} ГЭС**.",
        "", "# Технические детали", "", "## Достаточность и ограничения", "",
        "Топология, общий водный объект и отдельный гидрологический ряд не являются доказательством "
        "воздействия. Для причинного вывода нужен отдельный доказательный дизайн.",
        "", "## Источники", "",
        "DWH: `bridge_hpp_hydrology_station`, `vw_hpp_hydrology_daily`, "
        "`vw_hpp_hydrology_quarterly`, `vw_hpp_hydrology_quarterly_association`.",
    ]
    requirements = [
        {"requirement_id": "HPP_HYDROLOGY_RELATIONS", "evidence_type": "TOPOLOGY",
         "status": "SATISFIED" if int(topology["bridge_row_count"] or 0) else "MISSING",
         "evidence_ids": ["topology"], "reason": "source-backed bridge aggregation"},
        {"requirement_id": "HYDROLOGY_COVERAGE", "evidence_type": "TEMPORAL",
         "status": "SATISFIED" if int(hydrology["observation_count"] or 0) else "MISSING",
         "evidence_ids": ["hydrology"], "reason": "parameter-specific daily observations"},
        {"requirement_id": "TEMPORAL_OVERLAP", "evidence_type": "NUMERIC",
         "status": "SATISFIED" if valid_overlap else "MISSING",
         "evidence_ids": ["quarterly_overlap"] if valid_overlap else [],
         "reason": "exact-quarter generation/hydrology pairs required"},
        {"requirement_id": "STATISTICAL_ASSOCIATION", "evidence_type": "STATISTICAL",
         "status": "SATISFIED" if valid_association else "MISSING",
         "evidence_ids": ["association"] if valid_association else [],
         "reason": "non-null correlation and at least four paired quarters required"},
    ]
    if impact:
        requirements.append({
            "requirement_id": "HYDROLOGICAL_IMPACT_EVIDENCE",
            "evidence_type": "HYDROLOGICAL_IMPACT_EVIDENCE",
            "status": "SATISFIED" if (valid_association or valid_overlap or comparable_roles) else "MISSING",
            "evidence_ids": (["upstream_downstream"] if comparable_roles else
                             ["association"] if valid_association else
                             ["quarterly_overlap"] if valid_overlap else []),
            "reason": ("a deterministic analytical diagnostic is available; it is not a causal design"
                       if (valid_association or valid_overlap or comparable_roles)
                       else "topology and generic hydrology do not establish HPP impact"),
        })
    demand = {**classification, "need_dwh": True, "need_graph": False,
              "subtasks": decompose_semantic_query(question, classification)}
    return {
        "report": "\n".join(lines), "decision_state": "PARTIAL", "demand": demand,
        "evidence": {"dwh": {"sql_results": results, "sql_failures": []},
                     "adaptive_evidence": {"query_intent": classification["intent"],
                         "semantic_intents": classification["semantic_intents"],
                         "subtasks": demand["subtasks"], "requirements": requirements,
                         "evidence_items": [
                             {"evidence_id": item["name"], "store": "dwh",
                              "evidence_type": "IMPACT_DIAGNOSTIC"} for item in results
                         ],
                         "coverage": {"requirements": requirements, "decision": "PARTIAL",
                                      "missing_mandatory": [item["requirement_id"] for item in requirements
                                                            if item["status"] == "MISSING"]},
                         "consistency_checks": {"status": "PASS",
                                                "null_association_is_success": False,
                                                "causal_inference_allowed": False}}},
        "metadata": {"retrieval": "deterministic_hpp_hydrology_relationship",
                     "retrieval_status": "COMPLETED", "synthesis_skipped": True,
                     "llm_usage": "none_deterministic_path"},
    }


def _application_entity_id(value: Any) -> str | None:
    match = ENTITY_IRI_RE.fullmatch(str(value or "").strip())
    return match.group("entity_id").lower() if match else None


def _resolve_hydropower_identity_bridge(
    graph_records: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Resolve only an exact shared KG/DWH ID for graph-typed HPP entities."""
    typed: dict[str, str] = {}
    for record in graph_records:
        payload = record.get("result") if "result" in record else record
        for row in (payload or {}).get("rows", []):
            if not isinstance(row, dict):
                continue
            predicate = str(row.get("predicate") or "").rsplit("/", 1)[-1].rsplit("#", 1)[-1]
            object_name = str(row.get("object") or "").rsplit("/", 1)[-1].rsplit("#", 1)[-1]
            iri = str(row.get("subject") or "")
            entity_id = _application_entity_id(iri)
            if predicate.casefold() == "type" and object_name.casefold() == "hydropowerplant" and entity_id:
                typed[entity_id] = iri
    if not typed:
        return {"status": "NOT_APPLICABLE", "mappings": [], "unresolved_graph_iris": []}, None
    quoted = ", ".join(f"'{entity_id}'" for entity_id in sorted(typed))
    sql = (
        "SELECT entity_id, facility_type, source_type, gem_location_id "
        "FROM dim_energy_facility "
        f"WHERE entity_id IN ({quoted}) AND facility_type = 'hydropower_plant'"
    )
    result = run_readonly_sql(sql, limit=max(1, len(typed)))
    resolved = {
        str(row.get("entity_id")): row
        for row in result.get("rows", [])
        if isinstance(row, dict) and str(row.get("entity_id")) in typed
    }
    mappings = [
        {
            "graph_iri": typed[entity_id],
            "canonical_entity_id": entity_id,
            "match_basis": "exact shared entity_id",
            "facility_type": resolved[entity_id].get("facility_type"),
            "source_type": resolved[entity_id].get("source_type"),
            "gem_location_id": resolved[entity_id].get("gem_location_id"),
        }
        for entity_id in sorted(resolved)
    ]
    unresolved = [typed[entity_id] for entity_id in sorted(typed) if entity_id not in resolved]
    return {
        "status": "RESOLVED" if mappings and not unresolved else "UNRESOLVED",
        "mappings": mappings,
        "unresolved_graph_iris": unresolved,
        "name_fallback_used": False,
    }, result


def enforce_authoritative_decision(report: str, decision: DecisionState | str) -> str:
    """Keep the backend state authoritative without leaking debug labels to users."""
    _ = decision.value if isinstance(decision, DecisionState) else str(decision)
    cleaned = re.sub(r"<!--\s*authoritative-decision:[^>]+-->", "", str(report or ""), flags=re.I)
    cleaned = re.sub(r"^\s*>?\s*Backend decision:\s*\*\*[^*]+\*\*\s*$", "", cleaned,
                     flags=re.I | re.M)
    # A model-emitted state label cannot override the structured backend field.
    # Remove standalone labels from prose; callers expose ``decision_state`` in
    # structured metadata and developer traces instead.
    cleaned = re.sub(
        r"(?im)^\s*(?:\*\*)?(?:ANSWER|PARTIAL|RETRIEVE_MORE|ABSTAIN)(?:\*\*)?\s*$",
        "",
        cleaned,
    )
    return re.sub(r"\n{3,}", "\n\n", cleaned).strip()


def _retrieved_row_count(evidence: dict[str, Any]) -> int:
    total = 0
    for store in ("dwh", "graph", "gis", "earth_observation"):
        payload = evidence.get(store) or {}
        for key in ("sql_results", "graph_searches", "sparql_results", "results"):
            for item in payload.get(key) or []:
                result = item.get("result") if isinstance(item, dict) else None
                if isinstance(result, dict):
                    total += int(result.get("row_count") or len(result.get("rows") or []))
    return total


def _is_empty_or_contradictory_answer(report: str) -> bool:
    text = " ".join(str(report or "").casefold().split())
    return any(marker in text for marker in (
        "no source-backed evidence was retrieved",
        "доступных данных недостаточно для более сильного вывода",
        "подтверждённых entity-level связей, достаточных для требуемого вывода, не найдено",
    ))


STRUCTURED_OUTPUT_REPAIR_SYSTEM = """
Ты исправляешь структурированный JSON для внутреннего pipeline AI-For-Energy.

Верни ТОЛЬКО один валидный JSON object без Markdown fences, комментариев и
пояснений. Сохрани смысл исходного запроса и соблюдай JSON contract из
первоначальной system instruction. Не отвечай пользователю и не добавляй факты.
""".strip()


QUESTION_STOPWORDS = {
    "and", "are", "for", "from", "how", "the", "what", "which", "with",
    "как", "какие", "какой", "которая", "которые", "между", "они", "река",
    "реке", "реки", "рекой", "связана", "связаны", "что", "это",
}


def _question_terms(question: str) -> list[str]:
    """Return stable entity-oriented fallback terms without using an LLM."""
    values = re.findall(
        r"[^\W\d_][\w-]{2,}",
        str(question or ""),
        flags=re.UNICODE,
    )
    return _dedupe(
        [
            value
            for value in values
            if value.casefold() not in QUESTION_STOPWORDS
        ]
    )[:MAX_GRAPH_SEARCH_TERMS]


def _fallback_chat_title(question: str) -> str:
    words = str(question or "").strip().split()
    title = " ".join(words[:7]).strip(" \t\r\n.,:;!?\"'")
    return title[:120] or "Анализ данных"


def _fallback_decision_demand(question: str) -> dict[str, Any]:
    normalized = str(question or "").casefold()
    graph_markers = (
        "связ", "располож", "объект", "станц", "гидропост", "river",
        "relationship", "located", "station",
    )
    dwh_markers = (
        "динами", "тренд", "выработ", "тариф", "мощност", "значен", "год",
        "месяц", "квартал", "time", "trend", "generation", "tariff",
        "capacity", "value",
    )
    need_graph = any(marker in normalized for marker in graph_markers)
    need_dwh = any(marker in normalized for marker in dwh_markers)
    if not need_graph and not need_dwh:
        need_graph = True
        need_dwh = True

    terms = _question_terms(question)
    intent = (
        "relationship_analysis"
        if need_graph and not need_dwh
        else "general_analysis"
    )
    return {
        "chat_title": _fallback_chat_title(question),
        "intent": intent,
        "domain": ["hydrology", "hydropower"],
        "entities": terms,
        "metrics": [],
        "time_constraints": {
            "start": None,
            "end": None,
            "granularity": None,
        },
        "dwh_search_terms": terms if need_dwh else [],
        "graph_search_terms": terms if need_graph else [],
        "need_dwh": need_dwh,
        "need_graph": need_graph,
        "analysis_tasks": [intent],
        "notes": "Deterministic fallback used after malformed planner JSON.",
    }


def _fallback_retrieval_plan(
    question: str,
    demand: dict[str, Any],
) -> dict[str, Any]:
    graph_terms = _dedupe(
        [str(value) for value in demand.get("entities", [])]
        + [str(value) for value in demand.get("graph_search_terms", [])]
        + _question_terms(question)
    )[:MAX_GRAPH_SEARCH_TERMS]
    return {
        "selected_datasets": [],
        "sql_queries": [],
        "graph_search_terms": graph_terms,
        "sparql_queries": [],
        "retrieval_notes": (
            "Deterministic safe fallback used after malformed retrieval-plan "
            "JSON; graph search/neighborhood retrieval remains enabled."
        ),
    }


def _parse_plan_with_repair(
    *,
    runtime: Any,
    raw: str,
    initial_meta: dict[str, Any],
    original_system: str,
    original_user: str,
    max_tokens: int,
    fallback: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Parse planner JSON, perform one bounded repair, then fail safely."""
    try:
        return _extract_json_object(raw), {
            **initial_meta,
            "structured_output": {"status": "valid"},
        }
    except (ValueError, json.JSONDecodeError) as initial_exc:
        repair_user = (
            "ORIGINAL INPUT:\n"
            + original_user
            + "\n\nINVALID RESPONSE:\n"
            + str(raw or "")[:12000]
            + "\n\nReturn a corrected JSON object only."
        )
        try:
            repaired_raw, repair_meta = runtime.invoke(
                system=(
                    original_system
                    + "\n\n"
                    + STRUCTURED_OUTPUT_REPAIR_SYSTEM
                ),
                user=repair_user,
                max_tokens=max_tokens,
            )
            parsed = _extract_json_object(repaired_raw)
            return parsed, {
                **initial_meta,
                "structured_output": {
                    "status": "repaired",
                    "initial_error": type(initial_exc).__name__,
                    "repair": repair_meta,
                },
            }
        except Exception as repair_exc:
            return fallback, {
                **initial_meta,
                "structured_output": {
                    "status": "deterministic_fallback",
                    "initial_error": type(initial_exc).__name__,
                    "repair_error": type(repair_exc).__name__,
                },
            }


@dataclass
class AnthropicRuntime:
    model: str
    api_key: str | None = None

    def __post_init__(self) -> None:
        self.provider = "anthropic"
        api_key = (self.api_key or os.getenv("ANTHROPIC_API_KEY", "")).strip()

        if not api_key:
            raise RuntimeError(
                "ANTHROPIC_API_KEY is not configured in .env"
            )

        if not self.model:
            raise RuntimeError(
                "CLAUDE_MODEL is not configured in .env"
            )

        import anthropic

        self.sdk_version = getattr(
            anthropic,
            "__version__",
            "unknown",
        )
        self.client = anthropic.Anthropic(
            api_key=api_key
        )

    def invoke(
        self,
        *,
        system: str,
        user: str,
        max_tokens: int,
    ) -> tuple[str, dict[str, Any]]:
        """
        Tool-free Anthropic call.

        `temperature` is intentionally omitted because the Anthropic SDK
        installed in this project rejected that keyword earlier.
        """
        response = self.client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[
                {
                    "role": "user",
                    "content": user,
                }
            ],
        )

        texts: list[str] = []

        for block in response.content:
            block_type = getattr(
                block,
                "type",
                "",
            )

            if block_type == "text":
                text_value = str(
                    getattr(
                        block,
                        "text",
                        "",
                    )
                    or ""
                ).strip()

                if text_value:
                    texts.append(text_value)

        content = "\n".join(
            texts
        ).strip()

        if not content:
            raise RuntimeError(
                "Anthropic returned an empty text response"
            )

        usage = getattr(
            response,
            "usage",
            None,
        )

        if hasattr(
            usage,
            "model_dump",
        ):
            usage_value: Any = (
                usage.model_dump()
            )
        else:
            usage_value = str(
                usage
            )

        metadata = {
            "model": self.model,
            "sdk_version": self.sdk_version,
            "stop_reason": getattr(
                response,
                "stop_reason",
                None,
            ),
            "usage": usage_value,
        }

        return content, metadata

    def continue_text(
        self,
        *,
        system: str,
        original_user: str,
        partial_answer: str,
        max_tokens: int = 3000,
    ) -> tuple[str, dict[str, Any]]:
        response = self.client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[
                {
                    "role": "user",
                    "content": original_user,
                },
                {
                    "role": "assistant",
                    "content": partial_answer,
                },
                {
                    "role": "user",
                    "content": (
                        "Продолжи отчет ровно с места остановки. "
                        "Не повторяй уже написанные разделы. "
                        "Обязательно заверши отчет полностью."
                    ),
                },
            ],
        )

        texts = []

        for block in response.content:
            if getattr(
                block,
                "type",
                "",
            ) == "text":
                part = str(
                    getattr(
                        block,
                        "text",
                        "",
                    )
                    or ""
                ).strip()

                if part:
                    texts.append(part)

        content = "\n".join(
            texts
        ).strip()

        if not content:
            raise RuntimeError(
                "Anthropic continuation returned empty text"
            )

        return content, {
            "model": self.model,
            "stop_reason": getattr(
                response,
                "stop_reason",
                None,
            ),
        }


@dataclass
class OpenAICompatibleRuntime:
    provider: str
    model: str
    base_url: str
    api_key: str | None = None

    def _messages(self, messages: list[dict[str, str]], max_tokens: int):
        import httpx

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        if self.provider == "ollama":
            url = self.base_url.rstrip("/") + "/api/chat"
            payload = {"model": self.model, "messages": messages, "stream": False}
        else:
            url = self.base_url.rstrip("/") + "/chat/completions"
            payload = {
                "model": self.model,
                "messages": messages,
                "max_completion_tokens": max_tokens,
            }
        response = httpx.post(url, headers=headers, json=payload, timeout=180.0)
        if (
            self.provider == "openai"
            and response.status_code == 400
            and "max_completion_tokens" in response.text
        ):
            payload["max_tokens"] = payload.pop("max_completion_tokens")
            response = httpx.post(url, headers=headers, json=payload, timeout=180.0)
        response.raise_for_status()
        data = response.json()
        if self.provider == "ollama":
            content = str((data.get("message") or {}).get("content") or "").strip()
            usage = {
                "prompt_tokens": data.get("prompt_eval_count"),
                "completion_tokens": data.get("eval_count"),
            }
            stop_reason = data.get("done_reason")
        else:
            choice = (data.get("choices") or [{}])[0]
            content = str((choice.get("message") or {}).get("content") or "").strip()
            usage = data.get("usage")
            stop_reason = choice.get("finish_reason")
        if not content:
            raise RuntimeError(f"{self.provider} returned an empty text response")
        return content, {
            "provider": self.provider,
            "model": self.model,
            "usage": usage,
            "stop_reason": stop_reason,
        }

    def invoke(self, *, system: str, user: str, max_tokens: int):
        return self._messages(
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            max_tokens,
        )

    def continue_text(
        self,
        *,
        system: str,
        original_user: str,
        partial_answer: str,
        max_tokens: int = 3000,
    ):
        return self._messages(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": original_user},
                {"role": "assistant", "content": partial_answer},
                {"role": "user", "content": "Continue exactly where the report stopped; do not repeat completed sections."},
            ],
            max_tokens,
        )


@dataclass
class DisabledExternalRuntime:
    provider: str = "backend"
    model: str = "deterministic-local-planner"

    def invoke(self, **_: Any):
        raise RuntimeError("EXTERNAL_LLM_DISABLED_FOR_AI_SU_LOCAL")

    def continue_text(self, **_: Any):
        raise RuntimeError("EXTERNAL_LLM_DISABLED_FOR_AI_SU_LOCAL")


def classify_semantic_intent(question: str) -> dict[str, Any]:
    """Deterministic intent boundary; overview must not inherit impact semantics."""
    text = " ".join(str(question or "").casefold().split())
    dataset_analysis = any(marker in text for marker in (
        "анализ датасет", "проанализируй датасет", "анализ набора данных",
        "анализ данных платформ", "dataset analysis", "analyze dataset",
    ))
    station_discovery = any(marker in text for marker in (
        "гидропост", "гидрологическ станц", "hydropost", "hydrological station",
    )) and any(marker in text for marker in (
        "найди", "покажи", "перечисли", "выбери", "find", "show", "list", "select",
    ))
    ranking = any(marker in text for marker in (
        "наибольш", "максим", "самый полн", "лучшее покрыт", "most observations",
        "highest number", "best coverage",
    ))
    temporal_coverage = ranking or any(marker in text for marker in (
        "количеств наблюден", "покрыти", "coverage", "observation count",
    ))
    entity_summary = any(marker in text for marker in (
        "основн", "информац", "метадан", "summary", "metadata",
    ))
    hpp_hydrology_gap = (
        any(marker in text for marker in ("гэс", "гидроэлектростан", "hpp", "hydropower"))
        and any(marker in text for marker in ("гидролог", "вод", "hydrology", "water"))
        and any(marker in text for marker in (
            "не хватает", "недоста", "пробел", "полнот", "gap", "missing", "complete picture",
        ))
    )
    causal = any(marker in text for marker in (
        "вызывает", "приводит ли", "является ли причиной", "causes", "causal",
    ))
    impact = any(marker in text for marker in (
        "импакт", "воздейств", "влиян", "эффект", "impact", "influence", "effect",
    ))
    relationship = any(marker in text for marker in (
        "как связ", "есть ли связь", "связаны", "связь", "корреляц", "relationship", "associated", "correlation",
    ))
    water_balance = bool(re.search(r"\bводн\w*\s+баланс\w*\b", text)) or "water balance" in text
    inventory = any(marker in text for marker in (
        "какие реки", "какие есть реки", "какие озера", "какие есть озера",
        "какие озёра", "какие есть озёра", "какие водохранилища", "какие есть водохранилища",
        "список рек", "перечисли реки", "list rivers",
    )) or ("какие" in text and any(marker in text for marker in ("реки", "озера", "озёра", "водохранилищ")))
    overview = any(marker in text for marker in (
        "что можешь рассказать", "что есть по водн", "расскажи про водн",
        "какие данные есть по гидролог", "состояни водн", "анализ водн", "обзор водн",
        "водные ресурсы", "водных ресурсов", "анализ гидролог", "water resources overview",
    ))
    spatial = any(marker in text for marker in ("на карте", "координат", "геометри", "spatial"))
    provenance = any(marker in text for marker in ("источник", "происхождени", "provenance"))
    comparison = any(marker in text for marker in ("сравни", "comparison", "versus", " vs "))
    temporal = any(marker in text for marker in ("динамик", "тренд", "по времени", "timeseries", "trend"))

    if dataset_analysis:
        primary, intents = "DATASET_ANALYSIS", ["DATASET_ANALYSIS"]
    elif station_discovery:
        intents = ["STATION_DISCOVERY"]
        if temporal_coverage:
            intents.append("TEMPORAL_COVERAGE")
        if ranking:
            intents.append("RANKING")
        if entity_summary:
            intents.append("ENTITY_SUMMARY")
        primary = "STATION_DISCOVERY"
    elif hpp_hydrology_gap:
        primary, intents = "EVIDENCE_GAP_ANALYSIS", ["EVIDENCE_GAP_ANALYSIS", "HPP_HYDROLOGY"]
    elif causal:
        primary, intents = "CAUSAL_ANALYSIS", ["CAUSAL_ANALYSIS"]
    elif impact:
        primary, intents = "IMPACT_ANALYSIS", ["IMPACT_ANALYSIS"]
    elif relationship:
        primary, intents = "RELATIONSHIP", ["RELATIONSHIP"]
    elif water_balance:
        primary, intents = "WATER_BALANCE", ["DOMAIN_OVERVIEW", "WATER_BALANCE"]
    elif inventory:
        primary, intents = "RESOURCE_INVENTORY", ["RESOURCE_INVENTORY"]
    elif overview:
        primary, intents = "DOMAIN_OVERVIEW", ["DOMAIN_OVERVIEW"]
    elif spatial:
        primary, intents = "SPATIAL_ANALYSIS", ["SPATIAL_ANALYSIS"]
    elif provenance:
        primary, intents = "PROVENANCE", ["PROVENANCE"]
    elif comparison:
        primary, intents = "COMPARISON", ["COMPARISON"]
    elif temporal:
        primary, intents = "TEMPORAL_ANALYSIS", ["TEMPORAL_ANALYSIS"]
    else:
        primary, intents = "NUMERIC_SUMMARY", ["NUMERIC_SUMMARY"]
    return {"intent": primary, "semantic_intents": intents}


def decompose_semantic_query(question: str, classification: dict[str, Any]) -> list[dict[str, str]]:
    """Return bounded, observable subtasks for deterministic production intents."""
    intents = set(classification.get("semantic_intents") or [])
    if "STATION_DISCOVERY" in intents:
        tasks = [
            ("S1", "Resolve the requested river", "a basin-scoped river identity is resolved"),
            ("S2", "Find stations located on that river", "station membership is source-backed"),
        ]
        if "TEMPORAL_COVERAGE" in intents:
            tasks.append(("S3", "Count valid measurement rows and distinct observation days in the requested period", "per-station counts and period bounds are available"))
        if "RANKING" in intents:
            tasks.append(("S4", "Rank stations by valid measurement row count", "a deterministic top station is selected"))
        if "ENTITY_SUMMARY" in intents:
            tasks.append(("S5", "Fetch metadata and parameter coverage for the selected station", "human-readable station metadata is available"))
        tasks.append(("S6", "Render the evidence-grounded response", "the answer states the ranking metric and its provenance"))
    elif "EVIDENCE_GAP_ANALYSIS" in intents:
        tasks = [
            ("S1", "Count canonical HPP entities", "a canonical DWH aggregation is available"),
            ("S2", "Measure source-backed HPP-river-station coverage", "bridge coverage is quantified"),
            ("S3", "Measure generation and hydrology coverage", "periods and covered entities are quantified"),
            ("S4", "Check temporal overlap and analytical metrics", "null or insufficient metrics are treated as gaps"),
            ("S5", "Separate available evidence from missing evidence", "no not-retrieved fact is described as absent from the platform"),
        ]
    elif intents & {"RELATIONSHIP", "IMPACT_ANALYSIS", "CAUSAL_ANALYSIS"}:
        tasks = [
            ("S1", "Resolve source-backed HPP-hydrology topology", "HPP/station/river links are quantified"),
            ("S2", "Retrieve the requested hydrological parameter", "parameter-specific observations and period are available"),
            ("S3", "Check exact temporal overlap with HPP operations or generation", "paired periods are counted deterministically"),
            ("S4", "Validate analytical diagnostics", "null metrics and insufficient pairs remain explicit gaps"),
            ("S5", "Bound the conclusion", "topology, association and causality are not conflated"),
        ]
    else:
        tasks = [("S1", "Execute intent-aware retrieval", "mandatory evidence requirements are evaluated")]
    return [{"id": key, "task": task, "success_when": success} for key, task, success in tasks]


def normalize_semantic_demand(question: str, plan: dict[str, Any]) -> dict[str, Any]:
    classification = classify_semantic_intent(question)
    plan["intent"] = classification["intent"]
    plan["semantic_intents"] = classification["semantic_intents"]
    plan["subtasks"] = decompose_semantic_query(question, classification)
    if classification["intent"] == "STATION_DISCOVERY":
        plan["need_dwh"] = True
        plan["need_graph"] = True
        plan["analysis_tasks"] = list(classification["semantic_intents"])
        plan["dwh_search_terms"] = _dedupe([
            *(plan.get("dwh_search_terms") or []),
            "hydrological station", "observation count", "distinct observation days",
            "parameter coverage", "temporal coverage",
        ])
        plan["graph_search_terms"] = _dedupe([
            *(plan.get("graph_search_terms") or []), "Ile river", "hydrological station", "located on",
        ])[:MAX_GRAPH_SEARCH_TERMS]
    elif classification["intent"] == "EVIDENCE_GAP_ANALYSIS":
        plan["need_dwh"] = True
        plan["need_graph"] = True
        plan["analysis_tasks"] = list(classification["semantic_intents"])
        plan["dwh_search_terms"] = _dedupe([
            *(plan.get("dwh_search_terms") or []),
            "HPP hydrology closure", "HPP station bridge", "generation coverage",
            "hydrology temporal coverage", "quarterly association diagnostics",
        ])
    if classification["intent"] in {"DOMAIN_OVERVIEW", "RESOURCE_INVENTORY", "WATER_BALANCE"}:
        plan["need_dwh"] = classification["intent"] != "RESOURCE_INVENTORY"
        plan["need_graph"] = True
        plan["analysis_tasks"] = list(classification["semantic_intents"])
        plan["dwh_search_terms"] = _dedupe([
            *(plan.get("dwh_search_terms") or []),
            "hydrology observations", "discharge", "water level", "reservoir state",
            "temporal coverage", "water quality summary",
        ])
        plan["graph_search_terms"] = _dedupe([
            *(plan.get("graph_search_terms") or []),
            "river", "lake", "reservoir", "hydrological station",
        ])[:MAX_GRAPH_SEARCH_TERMS]
        plan["entities"] = []
    return plan


class DecisionPlanner:
    SYSTEM = """
Ты DecisionPlanner платформы AI-For-Energy.

Твоя задача НЕ отвечать пользователю. Твоя задача превратить вопрос в
структурированный retrieval demand для PostgreSQL DWH + GraphDB.

Верни ТОЛЬКО JSON. Никакого Markdown и пояснений вокруг JSON.

Не придумывай точные названия таблиц или колонок: на этом этапе ты еще не
видел схему DWH. Формируй только смысловые поисковые термы.

JSON CONTRACT:
{
  "chat_title": "3-7 word topic title in the same language as the user",
  "intent": "DOMAIN_OVERVIEW | RESOURCE_INVENTORY | ENTITY_LOOKUP | STATION_DISCOVERY | RANKING | NUMERIC_SUMMARY | TEMPORAL_COVERAGE | TEMPORAL_ANALYSIS | RELATIONSHIP | TOPOLOGY | IMPACT_ANALYSIS | CAUSAL_ANALYSIS | EVIDENCE_GAP_ANALYSIS | COMPARISON | PROVENANCE | SPATIAL_ANALYSIS | WATER_BALANCE",
  "domain": ["hydropower", "hydrology", "..."],
  "entities": ["названия объектов из вопроса"],
  "metrics": ["requested metric concepts"],
  "time_constraints": {
    "start": null,
    "end": null,
    "granularity": null
  },
  "dwh_search_terms": ["short English database-oriented terms"],
  "graph_search_terms": ["entity/relationship search terms"],
  "need_dwh": true,
  "need_graph": true,
  "analysis_tasks": ["trend", "growth_rate", "comparison", "..."],
  "notes": ""
}

Правила:
- Русский запрос можно нормализовать в короткие английские search terms.
- Для чисел, временных рядов, генерации, тарифов, мощностей и наблюдений
  need_dwh=true.
- Для объектов, связей, расположения, ownership, topology и provenance
  need_graph=true.
- chat_title должен кратко отражать тему диалога, быть на языке пользователя и не быть полным вопросом.
- Не отвечай на сам вопрос.
""".strip()

    def __init__(
        self,
        runtime: AnthropicRuntime,
    ) -> None:
        self.runtime = runtime

    def plan(
        self,
        question: str,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        user_text = (
            "USER QUESTION:\n"
            + question
        )
        raw, meta = self.runtime.invoke(
            system=self.SYSTEM,
            user=user_text,
            max_tokens=1600,
        )

        plan, meta = _parse_plan_with_repair(
            runtime=self.runtime,
            raw=raw,
            initial_meta=meta,
            original_system=self.SYSTEM,
            original_user=user_text,
            max_tokens=1600,
            fallback=_fallback_decision_demand(question),
        )

        plan.setdefault(
            "chat_title",
            "",
        )
        plan.setdefault(
            "intent",
            "general_analysis",
        )
        plan.setdefault(
            "domain",
            [],
        )
        plan.setdefault(
            "entities",
            [],
        )
        plan.setdefault(
            "metrics",
            [],
        )
        plan.setdefault(
            "time_constraints",
            {
                "start": None,
                "end": None,
                "granularity": None,
            },
        )
        plan.setdefault(
            "dwh_search_terms",
            [],
        )
        plan.setdefault(
            "graph_search_terms",
            [],
        )
        plan.setdefault(
            "need_dwh",
            True,
        )
        plan.setdefault(
            "need_graph",
            True,
        )
        plan.setdefault(
            "analysis_tasks",
            [],
        )
        plan.setdefault(
            "notes",
            "",
        )

        normalize_semantic_demand(question, plan)

        return plan, meta


def _normalize_hpp_hydrology_purposes(plan: dict[str, Any]) -> dict[str, Any]:
    """Prevent planner prose from claiming analytical support absent from its SQL."""
    for query in plan.get("sql_queries") or []:
        if not isinstance(query, dict):
            continue
        sql = str(query.get("sql") or "").casefold()
        if "vw_hpp_hydrology_daily" in sql:
            query["purpose"] = (
                "Retrieve discharge observations at source-backed HPP-linked stations for "
                "hydrological characterization and possible impact analysis when combined "
                "with sufficient operational evidence."
            )
        elif "vw_hpp_hydrology_quarterly_association" in sql:
            query["purpose"] = (
                "Retrieve precomputed generation-discharge association diagnostics; validity "
                "requires adequate paired observations and a non-null correlation and does "
                "not establish causality."
            )
        elif "vw_hpp_hydrology_quarterly" in sql:
            query["purpose"] = (
                "Retrieve temporally aligned quarterly HPP generation and hydrology values "
                "for deterministic analytical diagnostics; these observations alone do not "
                "establish causality."
            )
    return plan


class RetrievalPlanner:
    SYSTEM = """
Ты RetrievalPlanner платформы AI-For-Energy.

REGISTRY DATA RULES:
- For tariff/workforce/generation analysis, prefer vw_hydropower_registry_station_analysis and vw_hydropower_registry_correlation_summary when present.
- Source workforce columns are jobs/workplaces (рабочие места), NOT verified employee headcount.
- Never invent tariff currency/unit. The workbook source header is unit-unspecified.
- Never infer correlation direction from a few rows; use the deterministic correlation summary.

Ты получаешь:
- исходный вопрос;
- structured demand;
- canonical_entity_ids, если предыдущий GraphDB step уже разрешил сущности;
- ПОЛНУЮ реальную схему PostgreSQL DWH;
- реальный vocabulary summary GraphDB.

Твоя задача НЕ отвечать пользователю. Верни ТОЛЬКО JSON retrieval plan.

Используй ТОЛЬКО существующие table/view/column names из переданной схемы.

SQL:
- только SELECT или WITH;
- разрешены JOIN, CTE, GROUP BY, window functions, aggregates;
- не добавляй UPDATE/INSERT/DELETE/DDL;
- не ставь точку с запятой;
- для временного ряда обязательно ORDER BY времени;
- не угадывай единицы: извлекай unit column, если она существует;
- максимум 4 SQL queries;
- предпочитай компактные агрегированные результаты, а не тысячи raw rows.

GraphDB:
- graph_search_terms должны быть короткими entity/property terms;
- SPARQL только SELECT/ASK/CONSTRUCT/DESCRIBE;
- максимум 3 SPARQL queries;
- используй только реальные graph/type/predicate сведения из schema summary;
- если точный SPARQL ненадежен, оставь sparql_queries пустым: backend все равно
  выполнит graph entity search + neighborhood expansion.

JSON CONTRACT:
{
  "selected_datasets": ["existing_table_or_view"],
  "sql_queries": [
    {
      "name": "trend",
      "purpose": "what this retrieves",
      "sql": "SELECT ...",
      "limit": 120
    }
  ],
  "graph_search_terms": ["..."],
  "sparql_queries": [
    {
      "name": "graph_context",
      "purpose": "...",
      "query": "SELECT ...",
      "limit": 100
    }
  ],
  "retrieval_notes": ""
}

Если DWH схема уже содержит нужные данные, ОБЯЗАТЕЛЬНО сформируй SQL, а не
пиши, что нужен новый tool.

SPECIAL HYDROPOWER GENERATION RULE:
- If vw_hydropower_generation_normalized exists, use it for trend/comparison.
- fact_hydropower_generation_quarterly is RAW provenance data and may contain
  mixed cross-period scales when source units are unspecified.
- Never label generation values as kWh/MWh/GWh unless a source-backed unit field
  explicitly proves that unit.
- For facility joins use station_entity_id = dim_energy_facility.entity_id when
  those columns exist.

SPECIAL ILI-BALKHASH HYDROLOGY RULE:
- For HPP-to-hydrology questions prefer vw_hpp_hydrology_closure and the
  vw_hpp_hydrology_daily/monthly/quarterly views. These views contain only
  links derived from a shared source-backed canonical river.
- Join generation only at its native quarterly resolution through
  vw_hpp_hydrology_quarterly. Never downscale quarterly generation to daily
  or monthly values.
- Treat vw_hpp_hydrology_quarterly_association as statistical association,
  never as evidence of causality. Respect meets_coverage_threshold and the
  exact-previous-quarter flag before using aggregate or lagged values.
- For hydropost time series prefer vw_hydropost_observations. Its entity_id is
  the stable join key shared with GraphDB entity IRIs.
- In that view basin is the human project scope (for example
  "Ili-Balkhash Basin"), while basin_code preserves the source nomenclature
  (for example "BALHASH-ALAKOL"). Do not assume that either field contains
  the Russian river spelling "Или".
- After GraphDB identifies a station, filter observations by exact entity_id;
  do not join or filter only by translated station_name.
- Use water_object_name or station_name only for discovery, with Cyrillic and
  Latin alternatives when needed.
- If canonical_entity_ids are present, pass those exact IDs into DWH filters or
  joins where the real schema exposes the shared entity_id key.

""".strip()

    REPAIR_SYSTEM = """
Ты SQL repair planner.

Получаешь реальную DWH schema и неудачные read-only SELECT/WITH queries с
ошибками PostgreSQL. Верни ТОЛЬКО JSON:

{
  "sql_queries": [
    {
      "name": "repaired_name",
      "purpose": "...",
      "sql": "SELECT ...",
      "limit": 120
    }
  ]
}

Используй только реально существующие таблицы/колонки. Никакого write SQL.
Не ставь точку с запятой.
""".strip()

    def __init__(
        self,
        runtime: AnthropicRuntime,
    ) -> None:
        self.runtime = runtime

    def plan(
        self,
        *,
        question: str,
        demand: dict[str, Any],
        catalog: dict[str, Any],
        graph_vocabulary: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        payload = {
            "question": question,
            "demand": demand,
            "dwh_schema": _compact_catalog(
                catalog
            ),
            "graph_schema": _compact_graph_schema(
                graph_vocabulary
            ),
        }

        original_user = json.dumps(
            payload,
            ensure_ascii=False,
            default=_json_default,
        )

        raw, meta = self.runtime.invoke(
            system=self.SYSTEM,
            user=original_user,
            max_tokens=3200,
        )

        plan, meta = _parse_plan_with_repair(
            runtime=self.runtime,
            raw=raw,
            initial_meta=meta,
            original_system=self.SYSTEM,
            original_user=original_user,
            max_tokens=3200,
            fallback=_fallback_retrieval_plan(question, demand),
        )

        plan.setdefault(
            "selected_datasets",
            [],
        )
        plan.setdefault(
            "sql_queries",
            [],
        )
        plan.setdefault(
            "graph_search_terms",
            [],
        )
        plan.setdefault(
            "sparql_queries",
            [],
        )
        plan.setdefault(
            "retrieval_notes",
            "",
        )

        _normalize_hpp_hydrology_purposes(plan)

        return plan, meta

    def repair_sql(
        self,
        *,
        question: str,
        demand: dict[str, Any],
        catalog: dict[str, Any],
        failures: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        payload = {
            "question": question,
            "demand": demand,
            "dwh_schema": _compact_catalog(
                catalog
            ),
            "failed_queries": failures,
        }

        raw, meta = self.runtime.invoke(
            system=self.REPAIR_SYSTEM,
            user=json.dumps(
                payload,
                ensure_ascii=False,
                default=_json_default,
            ),
            max_tokens=2200,
        )

        parsed = _extract_json_object(
            raw
        )

        queries = parsed.get(
            "sql_queries",
            [],
        )

        if not isinstance(
            queries,
            list,
        ):
            queries = []

        return queries, meta


class DeterministicRetrievalPlanner:
    """Safe schema-pinned retrieval for AI-Su Local without an external LLM."""

    @staticmethod
    def _query(name: str, purpose: str, sql: str, limit: int = 120) -> dict[str, Any]:
        return {"name": name, "purpose": purpose, "sql": sql, "limit": limit}

    def plan(
        self,
        *,
        question: str,
        demand: dict[str, Any],
        catalog: dict[str, Any],
        graph_vocabulary: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        text = " ".join(str(question or "").casefold().split())
        queries: list[dict[str, Any]] = []
        selected: list[str] = []

        def add(dataset: str, query: dict[str, Any]) -> None:
            if dataset not in selected:
                selected.append(dataset)
            queries.append(query)

        units_query = any(marker in text for marker in ("единиц", "unit", "измерен"))
        if units_query:
            add("vw_hydropower_generation_registry", self._query(
                "generation_units",
                "Retrieve source-backed units and unit validation status for HPP generation.",
                "SELECT generation_unit, unit_status, COUNT(*) AS fact_count, "
                "MIN(year) AS period_start_year, MAX(year) AS period_end_year "
                "FROM vw_hydropower_generation_registry "
                "GROUP BY generation_unit, unit_status ORDER BY fact_count DESC",
            ))
            add("vw_hydropost_observations", self._query(
                "hydrology_units",
                "Retrieve source-backed parameter and unit combinations for hydrological observations.",
                "SELECT parameter_name, unit, COUNT(*) AS observation_count, "
                "MIN(observation_date) AS period_start, MAX(observation_date) AS period_end "
                "FROM vw_hydropost_observations "
                "GROUP BY parameter_name, unit ORDER BY observation_count DESC",
            ))

        if any(marker in text for marker in (
            "коррел", "влиян", "импакт", "эффект", "impact", "influence", "effect",
        )):
            add("vw_hpp_hydrology_quarterly_association", self._query(
                "hpp_hydrology_association",
                "Retrieve generation-discharge association diagnostics without causal interpretation.",
                "SELECT hpp_name, station_name, parameter_name, unit, generation_unit, "
                "paired_quarter_count, pearson_correlation, period_start, period_end, interpretation "
                "FROM vw_hpp_hydrology_quarterly_association "
                "ORDER BY paired_quarter_count DESC NULLS LAST",
            ))
            add("vw_hpp_hydrology_closure", self._query(
                "hpp_hydrology_closure",
                "Retrieve source-backed HPP/station closure and explicit evidence blockers.",
                "SELECT * FROM vw_hpp_hydrology_closure ORDER BY hpp_name",
            ))

        if any(marker in text for marker in ("выработ", "генерац", "generation")) and not any(
            item["name"] == "generation_units" for item in queries
        ):
            add("vw_hydropower_generation_registry", self._query(
                "hpp_generation",
                "Retrieve HPP generation at its native source resolution with unit status.",
                "SELECT station_name, year, quarter, generation_value, generation_unit, unit_status, source_name "
                "FROM vw_hydropower_generation_registry "
                "WHERE year >= 2024 ORDER BY station_name, year, quarter",
                250,
            ))

        if any(marker in text for marker in (
            "гидропост", "станц", "наблюден", "расход", "уров", "discharge", "station", "observation",
        )) and not any(item["name"] == "hydrology_units" for item in queries):
            add("vw_hydropost_observations", self._query(
                "hydropost_coverage",
                "Retrieve basin-scoped station, parameter, unit and temporal observation coverage.",
                "SELECT entity_id, station_name, water_object_name, parameter_name, unit, "
                "COUNT(*) AS observation_count, MIN(observation_date) AS period_start, "
                "MAX(observation_date) AS period_end "
                "FROM vw_hydropost_observations WHERE observation_date >= DATE '2024-01-01' "
                "GROUP BY entity_id, station_name, water_object_name, parameter_name, unit "
                "ORDER BY observation_count DESC",
                250,
            ))

        if any(marker in text for marker in ("тариф", "tariff")):
            add("vw_hydropower_tariff_registry", self._query(
                "hpp_tariffs",
                "Retrieve source tariff values without inventing an unspecified unit.",
                "SELECT station_name, tariff_value, tariff_value_raw, tariff_unit, unit_status, source_name "
                "FROM vw_hydropower_tariff_registry ORDER BY station_name",
            ))

        if any(marker in text for marker in ("персонал", "рабочи", "workforce", "jobs")):
            add("vw_hydropower_workforce_registry", self._query(
                "hpp_workforce",
                "Retrieve source-backed jobs/workplaces fields, not inferred employee headcount.",
                "SELECT station_name, female_jobs, male_jobs, total_jobs, total_jobs_derivation, source_name "
                "FROM vw_hydropower_workforce_registry ORDER BY station_name",
            ))

        if (not units_query or any(marker in text for marker in ("тополог", "связан", "reservoir", "river", "topology"))) and any(marker in text for marker in (
            "гэс", "водохранилищ", "рек", "тополог", "связан", "hpp", "reservoir", "river", "topology",
        )):
            add("vw_hydropower_topology", self._query(
                "hpp_topology",
                "Retrieve canonical HPP-to-river, reservoir and region topology.",
                "SELECT facility_entity_id, facility_name, capacity_mw, status, river_name, region_name, reservoir_name "
                "FROM vw_hydropower_topology ORDER BY facility_name",
            ))

        if bool(demand.get("need_dwh", True)) and not queries:
            add("vw_hydro_scope_entities", self._query(
                "basin_entities",
                "Retrieve canonical application entities in the Ile-Balkhash scope.",
                "SELECT entity_type, canonical_name, status, scope_name "
                "FROM vw_hydro_scope_entities ORDER BY entity_type, canonical_name",
                250,
            ))

        plan = {
            "selected_datasets": selected,
            "sql_queries": queries[:MAX_SQL_QUERIES],
            "graph_search_terms": _dedupe(
                [str(value) for value in demand.get("graph_search_terms", [])]
                + [str(value) for value in demand.get("entities", [])]
                + _question_terms(question)
            )[:MAX_GRAPH_SEARCH_TERMS],
            "sparql_queries": [],
            "retrieval_notes": "Schema-pinned deterministic AI-Su Local retrieval plan.",
        }
        return plan, {
            "provider": "backend",
            "model": None,
            "mode": "deterministic_local_retrieval",
        }

    def repair_sql(self, **_: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        return [], {"provider": "backend", "mode": "no_dynamic_sql_repair"}


class HybridRetriever:
    """
    Deterministic execution layer.

    LLMs may PLAN retrieval, but they never directly touch PostgreSQL/GraphDB.
    Every SQL/SPARQL statement goes through the V3 read-only validators and
    backend-enforced execution guards.
    """

    def __init__(
        self,
        retrieval_planner: RetrievalPlanner,
    ) -> None:
        self.retrieval_planner = (
            retrieval_planner
        )

    @staticmethod
    def _safe_query_limit(
        item: dict[str, Any],
        default: int,
        maximum: int,
    ) -> int:
        try:
            value = int(
                item.get(
                    "limit",
                    default,
                )
            )
        except Exception:
            value = default

        return max(
            1,
            min(
                value,
                maximum,
            ),
        )

    def _execute_sql_batch(
        self,
        queries: list[dict[str, Any]],
        visited_signatures: set[str] | None = None,
        execution_trace: list[dict[str, Any]] | None = None,
    ) -> tuple[
        list[dict[str, Any]],
        list[dict[str, Any]],
    ]:
        successes = []
        failures = []
        visited_signatures = visited_signatures if visited_signatures is not None else set()

        for item in queries[
            :MAX_SQL_QUERIES
        ]:
            if not isinstance(
                item,
                dict,
            ):
                continue

            sql = str(
                item.get(
                    "sql",
                    "",
                )
                or ""
            ).strip()

            if not sql:
                continue

            signature = "sql:" + hashlib.sha256(
                " ".join(sql.casefold().split()).encode("utf-8")
            ).hexdigest()
            if signature in visited_signatures:
                continue
            visited_signatures.add(signature)

            record = {
                "name": str(
                    item.get(
                        "name",
                        "query",
                    )
                ),
                "purpose": str(
                    item.get(
                        "purpose",
                        "",
                    )
                ),
                "sql": sql,
            }

            call_started = time.monotonic()
            try:
                result = run_readonly_sql(
                    sql,
                    limit=self._safe_query_limit(
                        item,
                        120,
                        250,
                    ),
                )

                successes.append(
                    {
                        **record,
                        "result": result,
                    }
                )
                if execution_trace is not None:
                    execution_trace.append({
                        "store": "dwh", "operation": record["name"],
                        "latency_ms": int((time.monotonic() - call_started) * 1000),
                        "records_retrieved": int(result.get("row_count") or 0), "status": "COMPLETED",
                    })

            except Exception as exc:
                failures.append(
                    {
                        **record,
                        "error": str(exc),
                    }
                )
                if execution_trace is not None:
                    execution_trace.append({
                        "store": "dwh", "operation": record["name"],
                        "latency_ms": int((time.monotonic() - call_started) * 1000),
                        "records_retrieved": 0, "status": "FAILED", "error": str(exc),
                    })

        return successes, failures

    @staticmethod
    def _collect_graph_iris(
        graph_searches: list[
            dict[str, Any]
        ],
    ) -> list[str]:
        values: list[str] = []

        for search_result in graph_searches:
            result = (
                search_result.get(
                    "result",
                    {}
                )
                or {}
            )

            for row in result.get(
                "rows",
                [],
            ):
                for key in (
                    "subject",
                    "object",
                ):
                    value = row.get(
                        key
                    )

                    if _application_entity_id(value):
                        values.append(
                            str(value)
                        )

        return _dedupe(
            values
        )[:MAX_GRAPH_NEIGHBORHOODS]

    def retrieve(
        self,
        *,
        question: str,
        demand: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        retrieval_started = time.monotonic()
        visited_signatures: set[str] = set()
        execution_trace: list[dict[str, Any]] = []

        def graph_call(operation: str, callback: Any) -> Any:
            started = time.monotonic()
            try:
                result = callback()
                execution_trace.append({
                    "store": "graph", "operation": operation,
                    "latency_ms": int((time.monotonic() - started) * 1000),
                    "records_retrieved": int((result or {}).get("row_count") or 0), "status": "COMPLETED",
                })
                return result
            except Exception as exc:
                execution_trace.append({
                    "store": "graph", "operation": operation,
                    "latency_ms": int((time.monotonic() - started) * 1000),
                    "records_retrieved": 0, "status": "FAILED", "error": str(exc),
                })
                raise

        def within_time_budget() -> bool:
            return (time.monotonic() - retrieval_started) * 1000 < MAX_RETRIEVAL_TIME_MS

        catalog = data_catalog(
            include_counts=True
        )

        graph_vocabulary: dict[str, Any]

        if bool(
            demand.get(
                "need_graph",
                True,
            )
        ):
            try:
                graph_vocabulary = graph_call("schema", graph_schema)
            except Exception as exc:
                graph_vocabulary = {
                    "error": str(exc),
                    "types": [],
                    "predicates": [],
                }
        else:
            graph_vocabulary = {
                "skipped": True,
                "types": [],
                "predicates": [],
            }

        # Resolve graph entities before SQL planning when both stores are
        # needed. Canonical IRIs become explicit planner inputs instead of
        # relying on a model to reproduce identifiers from entity names.
        demand_graph_terms = [
            str(value) for value in demand.get("graph_search_terms", [])
        ]
        demand_entities = [
            str(value) for value in demand.get("entities", [])
        ]
        graph_terms = _dedupe(
            demand_entities + demand_graph_terms
        )[:MAX_GRAPH_SEARCH_TERMS]
        graph_searches: list[dict[str, Any]] = []
        graph_neighborhoods: list[dict[str, Any]] = []
        sparql_results: list[dict[str, Any]] = []

        if bool(demand.get("need_graph", True)):
            for term in graph_terms:
                if not within_time_budget():
                    break
                visited_signatures.add(
                    "graph-search:" + hashlib.sha256(
                        term.casefold().encode("utf-8")
                    ).hexdigest()
                )
                try:
                    graph_searches.append({
                        "term": term,
                        "result": graph_call(f"search:{term}", lambda term=term: search_graph(term, limit=80)),
                    })
                except Exception as exc:
                    graph_searches.append({"term": term, "error": str(exc)})

            for iri in self._collect_graph_iris(graph_searches):
                if not within_time_budget():
                    break
                try:
                    graph_neighborhoods.append(
                        graph_call(f"neighborhood:{iri}", lambda iri=iri: graph_neighborhood(iri, limit=120, include_provenance=True))
                    )
                except Exception as exc:
                    graph_neighborhoods.append({"iri": iri, "error": str(exc)})

        identity_resolution = {"status": "NOT_APPLICABLE", "mappings": [], "unresolved_graph_iris": []}
        if bool(demand.get("need_graph", True)) and bool(demand.get("need_dwh", True)):
            bridge_started = time.monotonic()
            try:
                identity_resolution, bridge_result = _resolve_hydropower_identity_bridge(graph_neighborhoods)
                execution_trace.append({
                    "store": "dwh", "operation": "canonical_identity_bridge",
                    "latency_ms": int((time.monotonic() - bridge_started) * 1000),
                    "records_retrieved": int((bridge_result or {}).get("row_count") or 0), "status": "COMPLETED",
                })
            except Exception as exc:
                identity_resolution = {
                    "status": "UNRESOLVED", "mappings": [],
                    "unresolved_graph_iris": self._collect_graph_iris(graph_searches),
                    "name_fallback_used": False, "error": str(exc),
                }
                execution_trace.append({
                    "store": "dwh", "operation": "canonical_identity_bridge",
                    "latency_ms": int((time.monotonic() - bridge_started) * 1000),
                    "records_retrieved": 0, "status": "FAILED", "error": str(exc),
                })
        resolved_entity_ids = [item["canonical_entity_id"] for item in identity_resolution.get("mappings", [])]
        planner_demand = dict(demand)
        planner_demand["canonical_entity_ids"] = resolved_entity_ids
        planner_demand["canonical_entity_iris"] = [item["graph_iri"] for item in identity_resolution.get("mappings", [])]
        planner_demand["identity_resolution"] = identity_resolution

        retrieval_plan, retrieval_meta = (
            self.retrieval_planner.plan(
                question=question,
                demand=planner_demand,
                catalog=catalog,
                graph_vocabulary=graph_vocabulary,
            )
        )
        demand = planner_demand

        selected_datasets = _dedupe(
            [
                str(value)
                for value in retrieval_plan.get(
                    "selected_datasets",
                    [],
                )
            ]
        )

        descriptions = []

        for dataset in selected_datasets[
            :10
        ]:
            try:
                descriptions.append(
                    {
                        "dataset": dataset,
                        "description": (
                            describe_dataset(
                                dataset
                            )
                        ),
                    }
                )
            except Exception as exc:
                descriptions.append(
                    {
                        "dataset": dataset,
                        "error": str(exc),
                    }
                )

        sql_successes: list[
            dict[str, Any]
        ] = []
        sql_failures: list[
            dict[str, Any]
        ] = []
        sql_repair_meta: dict[
            str,
            Any,
        ] | None = None

        if bool(
            demand.get(
                "need_dwh",
                True,
            )
        ):
            queries = retrieval_plan.get(
                "sql_queries",
                [],
            )

            if not isinstance(
                queries,
                list,
            ):
                queries = []

            (
                sql_successes,
                sql_failures,
            ) = self._execute_sql_batch(
                queries,
                visited_signatures,
                execution_trace,
            )

            # One bounded repair pass. No agent loop.
            if (
                sql_failures
                and len(sql_successes)
                < 2
            ):
                try:
                    repaired, sql_repair_meta = (
                        self.retrieval_planner.repair_sql(
                            question=question,
                            demand=demand,
                            catalog=catalog,
                            failures=sql_failures,
                        )
                    )

                    (
                        repaired_successes,
                        repaired_failures,
                    ) = self._execute_sql_batch(
                        repaired,
                        visited_signatures,
                        execution_trace,
                    )

                    sql_successes.extend(
                        repaired_successes
                    )
                    sql_failures.extend(
                        repaired_failures
                    )

                except Exception as exc:
                    sql_failures.append(
                        {
                            "name": "repair_pass",
                            "purpose": (
                                "repair failed SQL"
                            ),
                            "error": str(exc),
                        }
                    )

        # The reverse dependency is also supported: a DWH result containing a
        # shared canonical IRI can seed a bounded GraphDB neighborhood lookup.
        if bool(demand.get("need_graph", True)):
            dwh_entity_iris: list[str] = []
            for sql_record in sql_successes:
                for row in (sql_record.get("result") or {}).get("rows", []):
                    if not isinstance(row, dict):
                        continue
                    for key in ("entity_id", "station_entity_id", "canonical_entity_id"):
                        value = row.get(key)
                        if _valid_http_iri(value):
                            dwh_entity_iris.append(str(value))
            visited_iris = {str(item.get("iri", "")) for item in graph_neighborhoods}
            for iri in _dedupe(dwh_entity_iris)[:MAX_GRAPH_NEIGHBORHOODS]:
                if not within_time_budget():
                    break
                if iri in visited_iris:
                    continue
                try:
                    graph_neighborhoods.append(
                        graph_call(f"neighborhood:{iri}", lambda iri=iri: graph_neighborhood(iri, limit=120, include_provenance=True))
                    )
                except Exception as exc:
                    graph_neighborhoods.append({"iri": iri, "error": str(exc)})

        plan_graph_terms = [
            str(value)
            for value in retrieval_plan.get(
                "graph_search_terms",
                [],
            )
        ]

        graph_terms = _dedupe(
            demand_entities
            + demand_graph_terms
            + plan_graph_terms
        )[:MAX_GRAPH_SEARCH_TERMS]

        if bool(
            demand.get(
                "need_graph",
                True,
            )
        ):
            searched_terms = {
                str(item.get("term", "")).casefold()
                for item in graph_searches
            }
            for term in graph_terms:
                if term.casefold() in searched_terms:
                    continue
                if not within_time_budget():
                    break
                try:
                    graph_searches.append(
                        {
                            "term": term,
                            "result": graph_call(f"search:{term}", lambda term=term: search_graph(term, limit=80)),
                        }
                    )
                except Exception as exc:
                    graph_searches.append(
                        {
                            "term": term,
                            "error": str(exc),
                        }
                    )

            iris = self._collect_graph_iris(graph_searches)

            visited_iris = {
                str(item.get("iri", "")) for item in graph_neighborhoods
            }
            for iri in iris:
                if iri in visited_iris:
                    continue
                if not within_time_budget():
                    break
                try:
                    graph_neighborhoods.append(
                        graph_call(f"neighborhood:{iri}", lambda iri=iri: graph_neighborhood(
                            iri, limit=120, include_provenance=True,
                        ))
                    )
                except Exception as exc:
                    graph_neighborhoods.append(
                        {
                            "iri": iri,
                            "error": str(exc),
                        }
                    )

            sparql_queries = retrieval_plan.get(
                "sparql_queries",
                [],
            )

            if not isinstance(
                sparql_queries,
                list,
            ):
                sparql_queries = []

            for item in sparql_queries[
                :MAX_SPARQL_QUERIES
            ]:
                if not isinstance(
                    item,
                    dict,
                ):
                    continue

                query = str(
                    item.get(
                        "query",
                        "",
                    )
                    or ""
                ).strip()

                if not query:
                    continue

                signature = "sparql:" + hashlib.sha256(
                    " ".join(query.casefold().split()).encode("utf-8")
                ).hexdigest()
                if signature in visited_signatures or not within_time_budget():
                    continue
                visited_signatures.add(signature)

                record = {
                    "name": str(
                        item.get(
                            "name",
                            "graph_query",
                        )
                    ),
                    "purpose": str(
                        item.get(
                            "purpose",
                            "",
                        )
                    ),
                    "query": query,
                }

                try:
                    record["result"] = graph_call(record["name"], lambda query=query, item=item: (
                        run_readonly_sparql(
                            query,
                            limit=self._safe_query_limit(
                                item,
                                100,
                                250,
                            ),
                        )
                    ))
                except Exception as exc:
                    record["error"] = str(
                        exc
                    )

                sparql_results.append(
                    record
                )

        try:
            coverage = source_coverage()
        except Exception as exc:
            coverage = {
                "status": "error",
                "error": str(exc),
            }

        try:
            snapshot = platform_snapshot()
        except Exception as exc:
            snapshot = {
                "status": "error",
                "error": str(exc),
            }

        evidence = {
            "retrieval_mode": (
                "planner -> deterministic hybrid retriever -> synthesizer"
            ),
            "question": question,
            "demand": demand,
            "retrieval_plan": retrieval_plan,
            "dwh": {
                "catalog_summary": {
                    "database": catalog.get(
                        "database"
                    ),
                    "dataset_count": catalog.get(
                        "dataset_count"
                    ),
                },
                "selected_dataset_descriptions": (
                    descriptions
                ),
                "sql_results": (
                    sql_successes
                ),
                "sql_failures": (
                    sql_failures
                ),
                "identity_resolution": identity_resolution,
            },
            "graph": {
                "schema": _compact_graph_schema(
                    graph_vocabulary
                ),
                "search_results": (
                    graph_searches
                ),
                "neighborhoods": (
                    graph_neighborhoods
                ),
                "sparql_results": (
                    sparql_results
                ),
            },
            "source_coverage": coverage,
            "platform_snapshot": snapshot,
            "retrieval_metrics": {
                "retrieval_latency_ms": int(
                    (time.monotonic() - retrieval_started) * 1000
                ),
                "visited_query_signatures": sorted(visited_signatures),
                "timeout_ms": MAX_RETRIEVAL_TIME_MS,
                "execution_trace": execution_trace,
            },
        }

        metadata = {
            "retrieval_planner": (
                retrieval_meta
            ),
            "sql_repair": (
                sql_repair_meta
            ),
            "selected_datasets": (
                selected_datasets
            ),
            "sql_success_count": len(
                sql_successes
            ),
            "sql_failure_count": len(
                sql_failures
            ),
            "graph_search_terms": (
                graph_terms
            ),
            "graph_neighborhood_count": len(
                graph_neighborhoods
            ),
            "sparql_query_count": len(
                sparql_results
            ),
            "retrieval_latency_ms": int(
                (time.monotonic() - retrieval_started) * 1000
            ),
            "visited_query_signature_count": len(visited_signatures),
        }

        return evidence, metadata


class DecisionSynthesizer:
    SYSTEM = """
Ты DecisionSynthesizer платформы AI-For-Energy.

REGISTRY GROUNDING RULES:
- If validation contains registry_verified_counts or registry_analysis_summary, those deterministic values override qualitative impressions from retrieved previews.
- Tariff values must NEVER be called rubles or thousands. The workbook column itself has no unit. Official Kazakhstan RES market context uses KZT/kWh, but label that explicitly as market context unless the source unit is verified.
- 'Женские рабочие места' and 'Мужские рабочие места' mean female/male JOBS/WORKPLACES. Do not call them verified employee headcount or actual staff gender composition.
- Use Pearson/Spearman coefficients from deterministic validation for correlation direction/strength. No causal claims from correlation.
- A preview of five rows is not total coverage. Use the validator row counts.
- If ecology data are absent in DWH/GraphDB, say the platform currently lacks direct ecological evidence. Do not present generic literature knowledge as platform evidence.

Retrieval УЖЕ полностью завершён backend-ом.
У тебя НЕТ tools и тебе НЕ нужно ничего искать дальше.

Ты получишь Evidence Bundle, содержащий:
- structured demand;
- typed evidence requirements, evidence items, coverage и retrieval trace;
- реальные DWH dataset descriptions;
- результаты READ-ONLY SQL;
- GraphDB search/neighborhood/SPARQL evidence;
- source coverage;
- platform snapshot.

Твоя задача: сразу сформировать ПОЛНЫЙ конечный отчет.

ЖЕСТКИЕ ПРАВИЛА:
1. Нельзя писать промежуточные фразы вроде «теперь посмотрю», «дополню анализ»
   или «нужно запросить». Retrieval уже закончен.
2. Численные выводы делай только из sql_results / graph evidence.
3. Не выдумывай значения, даты, единицы, связи, источники или причинность.
4. Не считай отсутствие данных нулём.
5. Если SQL query завершился ошибкой, не используй его как evidence.
6. Отделяй факты/SQL-агрегаты от интерпретации.
7. Для тренда укажи фактический период, значения и направление изменения,
   если эти значения есть в evidence.
8. Если evidence недостаточно, точно перечисли, что реально было проверено.
9. Не предлагай «добавить tool»: universal retrieval слой уже существует.
10. Ответ — Markdown на русском языке.

11. Если evidence содержит validation, правила validation имеют приоритет над
    свободной интерпретацией retrieval results.
12. Если PHYSICAL_UNIT_UNKNOWN=true/warning присутствует, не называй значения
    GWh/MWh/kWh и не делай capacity-factor/physical-impossibility выводов.
13. Если CROSS_PERIOD_SCALE_SHIFT_DETECTED присутствует, используй
    normalized source-scale values для тренда и явно называй нормализацию
    статистически inferred, а не подтвержденной конверсией единиц.
14. Не рассчитывай годовой YoY для неполного года (quarter_count < 4).

15. Пиши как аналитический отчет для человека, а не как лог пайплайна. Сначала дай короткий понятный вывод, затем детали.
16. Используй Markdown без экранирования: не ставь обратный слэш перед #, **, ` или таблицами. UI сам отрисует Markdown.
17. Не делай чрезмерно глубокую вложенность заголовков; обычно достаточно # и ##. Большие массивы чисел оформляй таблицей.
18. Технические имена SQL/SPARQL и validation rules выноси в последний раздел, если они не нужны для понимания основного вывода.
19. Учитывай adaptive_evidence.coverage.decision как backend-решение. При PARTIAL
    явно перечисляй missing/partial requirements; при ABSTAIN не достраивай ответ.
20. DIRECT — факт хранилища, COMPUTED — детерминированный расчет, INFERRED —
    подтвержденный graph path, INTERPRETED — только текстовая интерпретация.
    Не смешивай эти эпистемические уровни и не придумывай evidence/source IDs.
21. Не переопределяй и не печатай отдельный decision label: его назначает backend.
22. При PARTIAL temporal coverage называй максимум только «максимумом среди
    доступных наблюдений», не максимумом полного запрошенного периода.
23. В конце ответа добавь один fenced JSON-блок с меткой claim_trace_json:
    {"claims":[{"text":"точное утверждение из отчёта","epistemic_type":"DIRECT|COMPUTED|INFERRED|INTERPRETED","evidence_ids":["существующий ev-id"],"computation_id":null}]}
    Используй только evidence_id и computation_id из Evidence Bundle. Не назначай
    support_status: backend проверит ссылки. Если подтверждения нет, передай [].

ОБЯЗАТЕЛЬНАЯ СТРУКТУРА:
# Вывод
# Фактические данные
# Анализ
# Риски и ограничения
# Рекомендации
# Источники данных платформы

В последнем разделе перечисли реально использованные DWH datasets,
SQL retrieval names и GraphDB evidence. Не придумывай внешние источники.
""".strip()

    def __init__(
        self,
        runtime: AnthropicRuntime,
    ) -> None:
        self.runtime = runtime

    def synthesize(
        self,
        *,
        question: str,
        evidence: dict[str, Any],
    ) -> tuple[str, dict[str, Any]]:
        is_anthropic = str(
            getattr(self.runtime, "provider", "") or ""
        ).casefold() == "anthropic"
        evidence_state = build_evidence_state(
            question,
            evidence,
        )
        evidence_state_block = render_evidence_state(
            evidence_state
        )
        synthesis_evidence: dict[str, Any] = evidence
        synthesis_aliases = ()
        computation_aliases: dict[str, str] = {}
        if is_anthropic:
            (
                synthesis_evidence,
                synthesis_aliases,
                computation_aliases,
            ) = build_anthropic_synthesis_view(evidence)
        user_payload = (
            "ORIGINAL QUESTION:\n"
            + question
            + (("\n\n" + evidence_state_block) if is_anthropic else "")
            + "\n\nEVIDENCE BUNDLE:\n"
            + json.dumps(
                synthesis_evidence,
                ensure_ascii=False,
                default=_json_default,
            )
        )

        synthesis_system = (
            claude_synthesis_system(self.SYSTEM)
            if is_anthropic
            else self.SYSTEM
        )
        try:
            text_value, meta = self.runtime.invoke(
                system=synthesis_system,
                user=user_payload,
                max_tokens=6000,
            )
        except Exception as exc:
            if not is_anthropic or type(exc).__name__ != "BadRequestError":
                raise
            return safe_evidence_response(evidence_state), {
                "continuation": None,
                "evidence_contract": {
                    "version": CLAUDE_SYSTEM_PROMPT_VERSION,
                    "evidence_state": evidence_state.as_dict(),
                    "initial_violations": [],
                    "regeneration_attempted": False,
                    "status": "provider_bad_request_safe_fallback",
                    "provider_error_type": type(exc).__name__,
                },
                "deterministic_aliases": {
                    item.alias: item.evidence_id for item in synthesis_aliases
                },
                "computation_aliases": computation_aliases,
            }

        continuation_meta = None

        if str(
            meta.get(
                "stop_reason",
                "",
            )
        ).lower() in {
            "max_tokens",
            "max_output_tokens",
        }:
            try:
                continuation, continuation_meta = self.runtime.continue_text(
                    system=synthesis_system,
                    original_user=user_payload,
                    partial_answer=text_value,
                    max_tokens=3000,
                )
            except Exception as exc:
                if not is_anthropic or type(exc).__name__ != "BadRequestError":
                    raise
                continuation = ""
                continuation_meta = {
                    "status": "provider_bad_request_ignored",
                    "provider_error_type": type(exc).__name__,
                }

            text_value = (
                text_value.rstrip()
                + "\n\n"
                + continuation.lstrip()
            )

        meta["continuation"] = (
            continuation_meta
        )
        if is_anthropic:
            meta["deterministic_aliases"] = {
                item.alias: item.evidence_id for item in synthesis_aliases
            }
            meta["computation_aliases"] = computation_aliases

        if is_anthropic:
            initial_violations = validate_synthesis_draft(
                text_value,
                evidence_state,
            )
            contract_meta: dict[str, Any] = {
                "version": CLAUDE_SYSTEM_PROMPT_VERSION,
                "evidence_state": evidence_state.as_dict(),
                "initial_violations": [
                    violation.as_dict()
                    for violation in initial_violations
                ],
                "regeneration_attempted": False,
                "status": "passed",
            }

            if initial_violations:
                contract_meta["regeneration_attempted"] = True
                try:
                    regenerated, regeneration_meta = self.runtime.invoke(
                        system=synthesis_system,
                        user=build_regeneration_user(
                            user_payload,
                            text_value,
                            initial_violations,
                        ),
                        max_tokens=6000,
                    )
                except Exception as exc:
                    if type(exc).__name__ != "BadRequestError":
                        raise
                    text_value = safe_evidence_response(evidence_state)
                    contract_meta["remaining_violations"] = []
                    contract_meta["regeneration"] = {
                        "status": "provider_bad_request",
                        "provider_error_type": type(exc).__name__,
                    }
                    contract_meta["status"] = "safe_fallback"
                    meta["evidence_contract"] = contract_meta
                    return text_value, meta
                remaining_violations = validate_synthesis_draft(
                    regenerated,
                    evidence_state,
                )
                contract_meta["regeneration"] = regeneration_meta
                contract_meta["remaining_violations"] = [
                    violation.as_dict()
                    for violation in remaining_violations
                ]

                if remaining_violations:
                    text_value = safe_evidence_response(
                        evidence_state
                    )
                    contract_meta["status"] = "safe_fallback"
                else:
                    text_value = regenerated
                    contract_meta["status"] = "regenerated"

            meta["evidence_contract"] = contract_meta

        return text_value, meta


class DecisionPipeline:
    """
    Production Decision RAG pipeline.

    DecisionPlanner
        -> HybridRetriever
           -> DWH read-only SQL
           -> GraphDB retrieval
        -> DecisionSynthesizer

    There is deliberately NO open-ended Claude tool loop.
    """

    def __init__(
        self,
        runtime: Any | None = None,
        *,
        synthesis_provider: str = "claude",
    ) -> None:
        model = os.getenv("CLAUDE_MODEL", "").strip()
        self.runtime = runtime or (
            DisabledExternalRuntime()
            if synthesis_provider == "ai_su_local"
            else AnthropicRuntime(model=model)
        )
        self.synthesis_provider = synthesis_provider
        self.decision_planner = DecisionPlanner(self.runtime)
        self.retrieval_planner = (
            DeterministicRetrievalPlanner()
            if synthesis_provider == "ai_su_local"
            else RetrievalPlanner(self.runtime)
        )
        self.retriever = (
            HybridRetriever(
                self.retrieval_planner
            )
        )
        self.validator = EvidenceValidator()
        self.consistency_validator = EvidenceConsistencyValidator()
        self.requirement_analyzer = EvidenceRequirementAnalyzer()
        self.cross_store_planner = AdaptiveCrossStorePlanner()
        self.sufficiency_controller = EvidenceSufficiencyController()
        self.synthesizer = (
            DecisionSynthesizer(
                self.runtime
            )
        )

    def run(
        self,
        question: str,
    ) -> dict[str, Any]:
        semantic_fallback: dict[str, Any] | None = None
        if self.synthesis_provider == "ai_su_local":
            from .semantic_query_engine import answer as semantic_answer

            semantic_result = semantic_answer(question)
            if semantic_result is not None:
                if (semantic_result.get("metadata") or {}).get("error_class") != "PLANNER_FAILED":
                    return semantic_result
                semantic_fallback = semantic_result
        dataset_analysis = _dataset_analysis_summary(question)
        if dataset_analysis is not None:
            return dataset_analysis
        ili_discharge_dynamics = _ili_discharge_dynamics_summary(question)
        if ili_discharge_dynamics is not None:
            return ili_discharge_dynamics
        ili_station_ranking = _ili_station_ranking_summary(question)
        if ili_station_ranking is not None:
            return ili_station_ranking
        hydropost_inventory = _hydropost_inventory_summary(question)
        if hydropost_inventory is not None:
            return hydropost_inventory
        hpp_hydrology_gap = _hpp_hydrology_gap_summary(question)
        if hpp_hydrology_gap is not None:
            return hpp_hydrology_gap
        hpp_hydrology_relationship = _hpp_hydrology_relationship_summary(question)
        if hpp_hydrology_relationship is not None:
            return hpp_hydrology_relationship
        hpp_inventory = _hpp_inventory_summary(question)
        if hpp_inventory is not None:
            return hpp_inventory
        water_object_inventory = _water_object_inventory_summary(question)
        if water_object_inventory is not None:
            return water_object_inventory
        broad_generation = _broad_generation_summary(question)
        if broad_generation is not None:
            return broad_generation
        water_2026 = _water_2026_summary(question)
        if water_2026 is not None:
            return water_2026
        water_overview = _water_resources_overview_summary(question)
        if water_overview is not None:
            return water_overview
        if semantic_fallback is not None:
            return semantic_fallback
        blocked_object = out_of_scope_object(question)
        unsupported_domain = self.requirement_analyzer.is_out_of_domain(question)
        if blocked_object or unsupported_domain:
            scope_reason = (
                f"Объект «{blocked_object}» находится вне текущего "
                "рабочего домена Иле–Балхашского бассейна."
                if blocked_object
                else "Запрос находится вне энергетико-гидрологического домена платформы."
            )
            return {
                "report": (
                    "# Вывод\n\n"
                    f"{scope_reason}\n\n"
                    "# Ограничение данных\n\n"
                    "Decision Agent не выполнял принудительный обход DWH или "
                    "GraphDB и не формировал неподтвержденные факты."
                ),
                "decision_state": DecisionState.ABSTAIN.value,
                "demand": {
                    "question": question,
                    "scope": "out_of_scope",
                },
                "evidence": {
                    "scope": {
                        "status": "out_of_scope",
                        "domain": "Ile-Balkhash Basin",
                        "matched_object": blocked_object,
                    },
                    "adaptive_evidence": {
                        "requirements": [],
                        "retrieval_plan": {"steps": []},
                        "evidence_items": [],
                        "coverage": {
                            "requirements": [],
                            "decision": DecisionState.ABSTAIN.value,
                            "missing_mandatory": [],
                        },
                    },
                },
                "metadata": {
                    "scope": "out_of_scope",
                    "retrieval_skipped": True,
                    "synthesis_skipped": True,
                },
            }

        if self.synthesis_provider == "ai_su_local":
            demand = _fallback_decision_demand(question)
            normalize_semantic_demand(question, demand)
            normalized_question = question.casefold()
            if any(marker in normalized_question for marker in ("единиц", "unit", "измерен")):
                demand["entities"] = []
                demand["graph_search_terms"] = []
                demand["need_graph"] = False
                demand["need_dwh"] = True
            demand_meta = {
                "provider": "backend",
                "model": None,
                "mode": "deterministic_local_demand",
            }
        else:
            demand, demand_meta = self.decision_planner.plan(question)

        requirement_analysis = self.requirement_analyzer.analyze(
            question,
            demand,
        )
        requirements = requirement_analysis["requirements"]
        adaptive_plan = self.cross_store_planner.plan(question, requirements)

        evidence, retrieval_meta = (
            self.retriever.retrieve(
                question=question,
                demand=demand,
            )
        )

        validation = self.validator.validate(
            question=question,
            demand=demand,
            evidence=evidence,
        )

        evidence["validation"] = validation
        evidence["consistency_validation"] = self.consistency_validator.validate(evidence)
        evidence_items = evidence_items_from_bundle(requirements, evidence)
        from backend.eo.agent_bridge import collect_eo_for_agent
        eo_trace, eo_items, eo_missing = collect_eo_for_agent(question, demand, requirements)
        if eo_trace:
            evidence["earth_observation"] = eo_trace
            evidence_items.extend(eo_items)
        apply_trace_metrics(adaptive_plan, evidence, evidence_items)
        conflicts = detect_evidence_conflicts(requirements, evidence_items)
        quality_profiles = quality_profiles_from_bundle(evidence)
        computations = []
        question_lower = question.casefold()
        aggregate_op = next((name for markers, name in (
            (("максим", "наибольш", "maximum", " max "), "MAX"),
            (("миним", "наименьш", "minimum"), "MIN"),
            (("средн", "mean", "average"), "MEAN"),
            (("сумм", "sum", "total"), "SUM"),
            (("сколько", "count"), "COUNT"),
        ) if any(marker in question_lower for marker in markers)), None)
        if aggregate_op:
            for item in evidence_items:
                if item.store.value != "dwh" or not isinstance(item.value, dict):
                    continue
                rows = item.value.get("rows") or []
                candidate_values = []
                units = set()
                for row in rows:
                    if not isinstance(row, dict):
                        continue
                    value = next((row.get(key) for key in ("value_numeric", "generation_value", "value", "discharge") if isinstance(row.get(key), (int, float))), None)
                    if value is not None:
                        candidate_values.append((item, value))
                        unit = row.get("unit") or row.get("generation_unit")
                        if unit:
                            units.add(str(unit))
                if candidate_values and len(units) <= 1:
                    computations.append(compute_aggregate(
                        aggregate_op, candidate_values, unit=next(iter(units), None),
                        time_scope=item.time_range,
                    ))
        coverage = self.sufficiency_controller.evaluate(
            requirements,
            evidence_items,
            out_of_domain=bool(requirement_analysis.get("out_of_domain")),
            conflicts=conflicts,
            missing_reasons=eo_missing,
        )
        volume_requested = bool(eo_trace) and any(
            marker in question.casefold() for marker in ("объём", "объем", "volume", "кубометр")
        ) or (bool(eo_trace) and "площад" in question.casefold() and any(
            marker in question.casefold() for marker in ("сколько воды", "потерял", "потеряло")))
        if volume_requested:
            coverage = replace(coverage, decision=DecisionState.PARTIAL)
            evidence["earth_observation"]["volume_guard"] = "Surface area is not water volume; a validated level-volume or bathymetry model is required."
        evidence["adaptive_evidence"] = {
            "query_intent": demand.get("intent"),
            "semantic_intents": demand.get("semantic_intents") or [demand.get("intent")],
            "allowed_conclusions": (
                [
                    "describe available water-resource objects and hydrological data",
                    "summarize numeric and temporal coverage from retrieved evidence",
                    "identify missing components required for a complete water balance",
                ]
                if demand.get("intent") in {"DOMAIN_OVERVIEW", "RESOURCE_INVENTORY", "WATER_BALANCE"}
                else []
            ),
            "entities": requirement_analysis["entities"],
            "requirements": as_json(requirements),
            "store_capabilities": self.cross_store_planner.registry.to_dict(),
            "retrieval_plan": as_json(adaptive_plan),
            "evidence_items": as_json(evidence_items),
            "computations": as_json(computations),
            "conflicts": as_json(conflicts),
            "quality_profiles": as_json(quality_profiles),
            "coverage": as_json(coverage),
            "consistency_checks": evidence["consistency_validation"],
            "claim_evidence_links": [],
        }

        if self.synthesis_provider == "ai_su_local":
            from .ai_su_local import AiSuEvidenceSynthesizer, deterministic_fallback_report

            try:
                report, synthesis_meta = AiSuEvidenceSynthesizer().synthesize(
                    question=question,
                    evidence=evidence,
                    authoritative_decision=coverage.decision,
                )
            except Exception as exc:
                report = deterministic_fallback_report(
                    question, evidence, coverage.decision, failure=type(exc).__name__
                )
                synthesis_meta = {
                    "provider_requested": "ai_su_local",
                    "provider_effective": "backend",
                    "fallback_reason": type(exc).__name__,
                    "fallback_detail": str(exc)[:160],
                    "fallback_visible": True,
                    "status": "deterministic_safe_fallback",
                    "external_llm_called": False,
                }
        else:
            report, synthesis_meta = self.synthesizer.synthesize(
                question=question,
                evidence=evidence,
            )
            synthesis_meta = {
                **synthesis_meta,
                "provider_requested": "claude",
                "provider_effective": "anthropic",
            }
        retrieved_rows = _retrieved_row_count(evidence)
        if self.synthesis_provider == "ai_su_local" and retrieved_rows > 0 and _is_empty_or_contradictory_answer(report):
            report = deterministic_fallback_report(
                question, evidence, coverage.decision, failure="SEMANTIC_EMPTY_OUTPUT"
            )
            synthesis_meta = {
                **synthesis_meta,
                "provider_effective": "backend",
                "fallback_reason": "SEMANTIC_EMPTY_OUTPUT",
                "fallback_visible": True,
                "status": "deterministic_evidence_projection",
                "retrieved_rows": retrieved_rows,
            }
        if coverage.decision == DecisionState.ANSWER and _is_empty_or_contradictory_answer(report):
            coverage = replace(coverage, decision=DecisionState.PARTIAL)
            evidence["adaptive_evidence"]["coverage"] = as_json(coverage)
            evidence["adaptive_evidence"]["decision_reconciled"] = (
                "ANSWER_TO_PARTIAL_CONTRADICTION_GUARD"
            )
        report = enforce_authoritative_decision(report, coverage.decision)
        if volume_requested:
            report = enforce_authoritative_decision(
                "# Ограничение вывода\n\nПо площади водной поверхности нельзя вычислить потерю объёма воды. "
                "Нужны проверенные данные уровня и батиметрия либо зависимость уровень–объём. "
                "EO-наблюдение и расчёт площади, если доступны, приведены отдельно в evidence trace.",
                DecisionState.PARTIAL,
            )
        trace_match = re.search(r"```claim_trace_json\s*(\{.*?\})\s*```", report, re.S | re.I)
        proposed_claims = []
        if trace_match:
            try:
                parsed_trace = json.loads(trace_match.group(1))
                if isinstance(parsed_trace.get("claims"), list):
                    proposed_claims = parsed_trace["claims"]
            except (ValueError, AttributeError):
                evidence["adaptive_evidence"]["claim_trace_error"] = "invalid structured claim trace"
            report = report[:trace_match.start()].rstrip() + report[trace_match.end():]
        else:
            evidence["adaptive_evidence"]["claim_trace_error"] = "structured claim trace absent"
        alias_map = synthesis_meta.get("deterministic_aliases") or {}
        computation_alias_map = synthesis_meta.get("computation_aliases") or {}
        alias_contract_active = "evidence_contract" in synthesis_meta
        alias_errors: list[str] = []
        resolved_proposed_claims: list[dict[str, Any]] = []
        for claim_index, claim in enumerate(proposed_claims):
            if not isinstance(claim, dict):
                alias_errors.append(f"claim[{claim_index}]:INVALID_CLAIM")
                continue
            resolved_claim = dict(claim)
            resolved_evidence_ids: list[str] = []
            for reference in claim.get("evidence_ids") or []:
                real_id = (
                    alias_map.get(str(reference))
                    if alias_contract_active
                    else str(reference)
                )
                if real_id:
                    if real_id not in resolved_evidence_ids:
                        resolved_evidence_ids.append(real_id)
                else:
                    alias_errors.append(
                        f"claim[{claim_index}]:UNKNOWN_EVIDENCE_ALIAS:{reference}"
                    )
            resolved_claim["evidence_ids"] = resolved_evidence_ids
            computation_reference = claim.get("computation_id")
            if computation_reference:
                resolved_computation = (
                    computation_alias_map.get(str(computation_reference))
                    if alias_contract_active
                    else str(computation_reference)
                )
                if resolved_computation:
                    resolved_claim["computation_id"] = resolved_computation
                else:
                    resolved_claim["computation_id"] = None
                    alias_errors.append(
                        f"claim[{claim_index}]:UNKNOWN_COMPUTATION_ALIAS:{computation_reference}"
                    )
            resolved_proposed_claims.append(resolved_claim)
        proposed_claims = resolved_proposed_claims
        evidence["adaptive_evidence"]["claim_trace_alias_validation_errors"] = alias_errors
        validated_claims, claim_errors = validate_claims(proposed_claims, evidence_items, computations, report, conflicts)
        evidence["adaptive_evidence"]["claim_evidence_links"] = as_json(validated_claims)
        evidence["adaptive_evidence"]["claim_trace_validation_errors"] = claim_errors

        return {
            "report": report,
            "decision_state": coverage.decision.value,
            "demand": demand,
            "evidence": evidence,
            "metadata": {
                "decision_planner": (
                    demand_meta
                ),
                "retrieval": (
                    retrieval_meta
                ),
                "validation": {
                    "status": validation.get("status"),
                    "scope": validation.get("scope"),
                    "warning_count": len(
                        validation.get("warnings", [])
                    ),
                    "detected_scale_shift_count": len(
                        validation.get(
                            "detected_scale_shift_periods",
                            [],
                        )
                    ),
                },
                "adaptive_evidence": {
                    "decision": coverage.decision.value,
                    "requirement_count": len(requirements),
                    "evidence_count": len(evidence_items),
                    "retrieval_steps": len(adaptive_plan.steps),
                },
                "synthesis": (
                    synthesis_meta
                ),
            },
        }
