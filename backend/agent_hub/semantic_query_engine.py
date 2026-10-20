"""Catalog-aware semantic execution for natural in-domain questions.

The engine separates parsing, decomposition, retrieval and rendering.  It is
deliberately independent from an LLM: model synthesis may improve wording, but
cannot make retrieved rows disappear or drop one part of a multi-intent query.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any, Callable

from .profiler import observation_stats, platform_snapshot
from .retrieval import run_readonly_sql


DOMAIN_TERMS: dict[str, tuple[str, ...]] = {
    "HPP": ("гэс", "гидроэлектростан", "hpp", "hydropower", "тариф", "персонал", "рабочих мест"),
    "RIVERS": ("рек", "river"),
    "STATIONS": ("гидропост", "гидрологическ станц", "station", "пост наблюден"),
    "RESERVOIRS": ("водохранилищ", "reservoir"),
    "LAKES": ("озер", "озёр", "lake"),
    "HYDROLOGY": ("гидролог", "водн ресурс", "водных ресурс", "водные ресурс", "расход", "уров", "приток", "сброс", "water", "discharge", "inflow", "release"),
    "GENERATION": ("выработ", "генерац", "generation", "квартальн"),
    "WATER_QUALITY": ("качеств воды", "загряз", "минерализ", "quality"),
    "DATASET": ("датасет", "набор данных", "данных платформ", "dataset", "платформ"),
    "GIS": ("карт", "координат", "геометри", "gis", "spatial"),
    "EO": ("спутник", "sentinel", "copernicus", "eo", "earth observation"),
    "PROVENANCE": ("источник", "происхожд", "provenance", "документ"),
}

OPERATION_TERMS: dict[str, tuple[str, ...]] = {
    "LIST": ("какие", "перечис", "список", "что есть", "покажи все", "назови"),
    "COUNT": ("сколько", "количество", "число "),
    "RANK": ("рейтинг", "ранжир", "больше всего", "наибольш"),
    "MAX": ("самая", "самый", "максим", "наиболее"),
    "MIN": ("миним", "наименьш"),
    "AVG": ("средн", "average", "mean"),
    "COMPARE": ("сравни", "разниц", "отлич", "versus", " vs "),
    "TREND": ("динамик", "тренд", "менял", "изменял", "по месяц", "по кварт", "trend"),
    "COVERAGE": ("покрыт", "полнот", "наблюден", "coverage"),
    "RELATION": ("связ", "на каких", "расположен", "использует", "relation"),
    "STATISTICAL": ("корреляц", "коэффициент", "pearson", "spearman", "статистическ"),
    "IMPACT": ("влиян", "воздейств", "импакт", "эффект", "impact", "causal"),
    "GAP_ANALYSIS": ("не хватает", "пробел", "gap", "недоста"),
    "DATASET_PROFILE": ("анализ датасет", "проанализируй датасет", "анализ набора данных", "dataset analysis"),
    "SPATIAL": ("на карте", "координат", "геометри", "spatial", "gis"),
    "PROVENANCE": ("источник", "происхожд", "provenance", "документ"),
    "DESCRIBE": ("расскажи", "опиши", "анализ", "информац", "характерист"),
    "UNIT": ("единиц", "в чем измер", "unit"),
}

METRIC_TERMS: dict[str, tuple[str, ...]] = {
    "capacity": ("мощн", "capacity", "мвт"),
    "generation": ("выработ", "генерац", "generation"),
    "discharge": ("расход", "discharge", "м3/с", "m3/s"),
    "water_level": ("уров", "water level"),
    "inflow": ("приток", "inflow"),
    "release": ("сброс", "release"),
    "observations": ("наблюден", "измерен", "observation"),
    "tariff": ("тариф", "tariff"),
    "workforce": ("персонал", "рабоч", "workforce", "jobs"),
    "water_quality": ("качеств воды", "загряз", "минерализ", "quality"),
}


@dataclass(frozen=True)
class QueryFrame:
    question: str
    normalized: str
    domains: tuple[str, ...]
    operations: tuple[str, ...]
    metrics: tuple[str, ...]
    years: tuple[int, ...]
    quarters: tuple[int, ...]
    entities: tuple[str, ...]


@dataclass(frozen=True)
class Subtask:
    task_id: str
    semantic_type: str
    operation: str
    domain: str
    metric: str | None = None
    filters: tuple[dict[str, Any], ...] = ()
    time_range: dict[str, str] | None = None
    limit: int | None = None


@dataclass
class TaskResult:
    task_id: str
    status: str
    semantic_type: str
    rows: list[dict[str, Any]]
    row_count: int
    coverage: dict[str, Any]
    units: list[str]
    source_refs: list[str]
    human_summary: dict[str, Any]
    limitations: list[str] = field(default_factory=list)
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        # Public retrieval result contract. ``rows`` remains an executor-only
        # implementation detail; synthesis receives normalized domain facts.
        return {
            "task_id": self.task_id,
            "status": self.status,
            "semantic_type": self.semantic_type,
            "row_count": self.row_count,
            "facts": self.rows,
            "coverage": self.coverage,
            "units": self.units,
            "source_refs": self.source_refs,
            "limitations": self.limitations,
            "error": self.error,
        }


def _contains(text: str, terms: tuple[str, ...]) -> bool:
    return any(term in text for term in terms)


def parse_query(question: str) -> QueryFrame:
    normalized = " ".join(str(question or "").casefold().replace("ё", "е").split())
    normalized = normalized.replace("бассене", "бассейне").replace("илле", "иле")
    domains = [name for name, terms in DOMAIN_TERMS.items() if _contains(normalized, terms)]
    operations = [name for name, terms in OPERATION_TERMS.items() if _contains(normalized, terms)]
    metrics = [name for name, terms in METRIC_TERMS.items() if _contains(normalized, terms)]
    years = sorted({int(value) for value in re.findall(r"\b20\d{2}\b", normalized)})
    quarters = sorted({int(value) for value in re.findall(r"(?:q|квартал\w*\s*)([1-4])", normalized)})
    entities = []
    for canonical, aliases in {
        "Иле": ("или", "иле", "іле", "ili"),
        "Шарын": ("шарын", "чарын", "sharyn", "charyn"),
        "Каратал": ("каратал", "qaratal"),
        "Капшагайская ГЭС": ("капшагай", "қапшағай", "kapshagay"),
        "Мойнакская ГЭС": ("мойнак", "moynak"),
    }.items():
        if any(re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", normalized) for alias in aliases):
            entities.append(canonical)
    return QueryFrame(
        question=question, normalized=normalized, domains=tuple(domains),
        operations=tuple(operations), metrics=tuple(metrics), years=tuple(years),
        quarters=tuple(quarters), entities=tuple(entities),
    )


def _add(tasks: list[Subtask], semantic_type: str, operation: str, domain: str, metric: str | None = None) -> None:
    if semantic_type not in {task.semantic_type for task in tasks}:
        tasks.append(Subtask(f"S{len(tasks) + 1}", semantic_type, operation, domain, metric))


def decompose(frame: QueryFrame) -> list[Subtask]:
    domains, operations, metrics = set(frame.domains), set(frame.operations), set(frame.metrics)
    tasks: list[Subtask] = []
    if "DATASET_PROFILE" in operations or ("DATASET" in domains and operations & {"DESCRIBE", "COUNT", "COVERAGE"}):
        _add(tasks, "DATASET_PROFILE", "DATASET_PROFILE", "DATASET")
    if "HPP" in domains:
        if (operations & {"LIST", "COUNT", "DESCRIBE"} or not operations) and "RELATION" not in operations:
            _add(tasks, "HPP_LIST", "LIST", "HPP")
        if "capacity" in metrics and operations & {"MAX", "MIN", "RANK", "COMPARE"}:
            _add(tasks, "HPP_CAPACITY_RANKING", "RANK", "HPP", "capacity")
        if ("GENERATION" in domains or "generation" in metrics) and "UNIT" not in operations:
            if operations & {"TREND", "COMPARE", "MAX", "MIN", "AVG"} or "квартальн" in frame.normalized:
                _add(tasks, "QUARTERLY_GENERATION_COMPARISON", "COMPARE", "GENERATION", "generation")
        if "RIVERS" in domains and "RELATION" in operations:
            _add(tasks, "HPP_RIVER_RELATIONS", "RELATION", "HPP")
        if "RESERVOIRS" in domains and "RELATION" in operations:
            _add(tasks, "HPP_RESERVOIR_RELATIONS", "RELATION", "HPP")
        if "tariff" in metrics:
            _add(tasks, "HPP_TARIFF_SUMMARY", "DESCRIBE", "HPP", "tariff")
        if "workforce" in metrics:
            _add(tasks, "HPP_WORKFORCE_SUMMARY", "DESCRIBE", "HPP", "workforce")
    if "GENERATION" in domains and "UNIT" not in operations and not any(task.semantic_type == "QUARTERLY_GENERATION_COMPARISON" for task in tasks):
        _add(tasks, "QUARTERLY_GENERATION_COMPARISON", "COMPARE", "GENERATION", "generation")
    water_domains = domains & {"RIVERS", "LAKES", "RESERVOIRS"}
    if water_domains and (operations & {"LIST", "COUNT", "DESCRIBE"} or not operations) and not (
        "HPP" in domains and "RELATION" in operations
    ):
        _add(tasks, "WATER_OBJECT_INVENTORY", "LIST", "+".join(sorted(water_domains)))
    if "STATIONS" in domains:
        if operations & {"LIST", "COUNT", "DESCRIBE"} or not operations:
            _add(tasks, "STATION_INVENTORY", "LIST", "STATIONS")
        if operations & {"RANK", "MAX", "COVERAGE"} or "observations" in metrics:
            _add(tasks, "STATION_OBSERVATION_RANKING", "RANK", "STATIONS", "observations")
    if "UNIT" not in operations and ("WATER_QUALITY" in domains or "water_quality" in metrics):
        _add(tasks, "WATER_QUALITY_SUMMARY", "DESCRIBE", "WATER_QUALITY", "water_quality")
    elif "UNIT" not in operations and (domains & {"HYDROLOGY"} or metrics & {"discharge", "water_level", "inflow", "release"}):
        if operations & {"TREND", "COMPARE"}:
            _add(tasks, "HYDROLOGY_TEMPORAL", "TREND", "HYDROLOGY", next(iter(metrics), None))
        else:
            _add(tasks, "HYDROLOGY_SUMMARY", "DESCRIBE", "HYDROLOGY", next(iter(metrics), None))
            if frame.years and "DESCRIBE" in operations:
                _add(tasks, "HYDROLOGY_TEMPORAL", "TREND", "HYDROLOGY", next(iter(metrics), None))
    if "UNIT" in operations:
        _add(tasks, "UNIT_SUMMARY", "UNIT", "+".join(domains) or "PLATFORM")
    if operations & {"STATISTICAL", "IMPACT"}:
        _add(tasks, "HPP_HYDROLOGY_ANALYTICS", "IMPACT" if "IMPACT" in operations else "STATISTICAL", "HPP+HYDROLOGY")
    if "SPATIAL" in operations or "GIS" in domains:
        _add(tasks, "SPATIAL_COVERAGE", "SPATIAL", "GIS")
    if "PROVENANCE" in operations or "PROVENANCE" in domains:
        _add(tasks, "SOURCE_PROVENANCE", "PROVENANCE", "PROVENANCE")
    if "GAP_ANALYSIS" in operations:
        _add(tasks, "PLATFORM_GAPS", "GAP_ANALYSIS", "+".join(domains) or "PLATFORM")
    if not tasks and domains:
        if "HPP" in domains:
            _add(tasks, "HPP_LIST", "LIST", "HPP")
        elif water_domains:
            _add(tasks, "WATER_OBJECT_INVENTORY", "LIST", "+".join(sorted(water_domains)))
        elif "DATASET" in domains:
            _add(tasks, "DATASET_PROFILE", "DATASET_PROFILE", "DATASET")
        else:
            _add(tasks, "CATALOG_AWARE_SUMMARY", "DESCRIBE", "+".join(domains))
    return tasks


def _sql(sql: str, limit: int = 250) -> list[dict[str, Any]]:
    return list((run_readonly_sql(sql.strip(), limit=limit).get("rows") or []))


def _result(task: Subtask, rows: list[dict[str, Any]], *, sources: list[str],
            headline: str, bullets: list[str], coverage: dict[str, Any] | None = None,
            units: list[str] | None = None, limitations: list[str] | None = None) -> TaskResult:
    return TaskResult(
        task_id=task.task_id, status="SUCCESS" if rows else "EMPTY",
        semantic_type=task.semantic_type, rows=rows, row_count=len(rows),
        coverage=coverage or {}, units=units or [], source_refs=sources,
        human_summary={"headline": headline, "bullets": bullets, "limitations": limitations or []},
        limitations=limitations or [],
    )


def _hpp_list(task: Subtask, frame: QueryFrame) -> TaskResult:
    rows = _sql("""
        SELECT facility_name, capacity_mw, status, river_name, reservoir_name, region_name
        FROM vw_hydropower_topology ORDER BY facility_name
    """, 120)
    bullets = []
    for row in rows:
        attrs = []
        if row.get("capacity_mw") is not None: attrs.append(f"{row['capacity_mw']} МВт")
        if row.get("river_name"): attrs.append(f"река {row['river_name']}")
        if row.get("reservoir_name"): attrs.append(f"водохранилище {row['reservoir_name']}")
        if row.get("region_name"): attrs.append(str(row["region_name"]))
        bullets.append(f"**{row.get('facility_name')}**" + (" — " + "; ".join(attrs) if attrs else ""))
    return _result(task, rows, sources=["vw_hydropower_topology"],
                   headline=f"В канонической проекции найдено {len(rows)} ГЭС.", bullets=bullets,
                   coverage={"with_capacity": sum(r.get("capacity_mw") is not None for r in rows),
                             "with_river": sum(bool(r.get("river_name")) for r in rows)}, units=["MW"])


def _hpp_capacity(task: Subtask, frame: QueryFrame) -> TaskResult:
    rows = _sql("""
        SELECT facility_name, capacity_mw, status, river_name
        FROM vw_hydropower_topology WHERE capacity_mw IS NOT NULL
        ORDER BY capacity_mw DESC, facility_name
    """, 120)
    bullets = [f"{index}. **{row['facility_name']} — {row['capacity_mw']} МВт**"
               for index, row in enumerate(rows[:10], 1)]
    headline = (f"Самая мощная по подтверждённой capacity: {rows[0]['facility_name']} — "
                f"{rows[0]['capacity_mw']} МВт." if rows else "Подтверждённая мощность не найдена.")
    return _result(task, rows, sources=["vw_hydropower_topology"], headline=headline,
                   bullets=bullets, coverage={"ranked_hpp": len(rows)}, units=["MW"])


def _quarterly_generation(task: Subtask, frame: QueryFrame) -> TaskResult:
    year_filter = ""
    if frame.years:
        year_filter = " AND year BETWEEN %d AND %d" % (min(frame.years), max(frame.years))
    rows = _sql(f"""
        WITH ordered AS (
          SELECT station_name, year, quarter, generation_value, generation_unit, unit_status,
                 LAG(generation_value) OVER (PARTITION BY station_name, generation_unit, unit_status ORDER BY year, quarter) previous_value,
                 LAG(year * 4 + quarter) OVER (PARTITION BY station_name, generation_unit, unit_status ORDER BY year, quarter) previous_index
          FROM vw_hydropower_generation_registry WHERE generation_value IS NOT NULL {year_filter}
        )
        SELECT station_name, year, quarter, previous_value, generation_value,
               generation_value - previous_value AS quarter_difference, generation_unit, unit_status
        FROM ordered WHERE previous_value IS NOT NULL AND year * 4 + quarter = previous_index + 1
        ORDER BY ABS(generation_value - previous_value) DESC, station_name LIMIT 40
    """, 40)
    bullets = []
    for row in rows[:12]:
        diff = round(float(row["quarter_difference"]), 3) if row.get("quarter_difference") is not None else "—"
        bullets.append(f"**{row['station_name']}**, {row['year']} Q{row['quarter']}: "
                       f"{row['previous_value']} → {row['generation_value']}; Δ={diff} "
                       f"{row.get('generation_unit') or '(единица не указана)'}")
    return _result(task, rows, sources=["vw_hydropower_generation_registry"],
                   headline=f"Найдено {len(rows)} последовательных квартальных сравнений в пределах выборки.",
                   bullets=bullets, coverage={"comparison_rows": len(rows)},
                   units=sorted({str(r.get("generation_unit")) for r in rows if r.get("generation_unit")}),
                   limitations=["У исходных generation-фактов unit_status может быть UNSPECIFIED_IN_SOURCE."])


def _hpp_relation(task: Subtask, frame: QueryFrame) -> TaskResult:
    field = "reservoir_name" if task.semantic_type == "HPP_RESERVOIR_RELATIONS" else "river_name"
    label = "водохранилище" if field == "reservoir_name" else "река"
    rows = _sql(f"SELECT facility_name, {field} FROM vw_hydropower_topology "
                f"WHERE {field} IS NOT NULL ORDER BY facility_name", 120)
    bullets = [f"**{row['facility_name']}** → {row[field]}" for row in rows]
    return _result(task, rows, sources=["vw_hydropower_topology", "bridge_energy_relation"],
                   headline=f"Подтверждено {len(rows)} связей ГЭС → {label}.", bullets=bullets,
                   coverage={"pair_count": len(rows)})


def _water_objects(task: Subtask, frame: QueryFrame) -> TaskResult:
    domain = str(task.domain or "").casefold()
    types = [value for value in ("river", "lake", "reservoir") if value in domain]
    if not types: types = ["river", "lake", "reservoir"]
    literals = ",".join(f"'{value}'" for value in types)
    rows = _sql(f"SELECT entity_type, canonical_name, status, scope_name FROM vw_hydro_scope_entities "
                f"WHERE entity_type IN ({literals}) ORDER BY entity_type, canonical_name", 250)
    bullets = [f"**{row['canonical_name']}** ({row['entity_type']})" for row in rows]
    counts = {kind: sum(row.get("entity_type") == kind for row in rows) for kind in types}
    return _result(task, rows, sources=["vw_hydro_scope_entities", "bridge_hydro_scope_entity"],
                   headline="; ".join(f"{kind}: {count}" for kind, count in counts.items()) + ".",
                   bullets=bullets, coverage={"counts_by_type": counts})


def _stations(task: Subtask, frame: QueryFrame) -> TaskResult:
    from .entity_resolver import resolve_surface, resolve_water_object_names

    order = "observation_count DESC, station_name" if task.semantic_type == "STATION_OBSERVATION_RANKING" else "station_name"
    clauses: list[str] = []
    if task.time_range:
        if task.time_range.get("start"):
            clauses.append("observation_date >= DATE '%s'" % str(task.time_range["start"]).replace("'", "''"))
        if task.time_range.get("end"):
            clauses.append("observation_date <= DATE '%s'" % str(task.time_range["end"]).replace("'", "''"))
    for item in task.filters:
        if item.get("field") == "river" and item.get("operator") == "=":
            surface = str(item.get("value") or "")
            resolved = resolve_surface(surface, "river", limit=3)
            names = [str(row.get("canonical_name")) for row in resolved[:1] if row.get("canonical_name")]
            aliases = [str(row.get("matched_alias")) for row in resolved[:1] if row.get("matched_alias")]
            aliases.extend(
                str(alias) for row in resolved[:1] for alias in (row.get("aliases") or []) if alias
            )
            observed_names = resolve_water_object_names(surface)
            candidates = list(dict.fromkeys([surface, *names, *aliases, *observed_names]))
            literals = ",".join("'%s'" % value.replace("'", "''") for value in candidates)
            clauses.append(f"LOWER(water_object_name) IN ({literals.lower()})")
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    rows = _sql(f"""
        SELECT station_name, water_object_name, latitude, longitude,
               COUNT(*) FILTER (WHERE value_numeric IS NOT NULL OR NULLIF(value_text, '') IS NOT NULL) observation_count,
               COUNT(DISTINCT parameter_name) parameter_count,
               MIN(observation_date) period_start, MAX(observation_date) period_end
        FROM vw_hydropost_observations {where}
        GROUP BY station_name, water_object_name, latitude, longitude ORDER BY {order}
    """, task.limit or 150)
    display = rows[:10] if task.semantic_type == "STATION_OBSERVATION_RANKING" else rows
    bullets = [f"**{row['station_name']}** — {row.get('water_object_name') or 'объект не указан'}; "
               f"{row['observation_count']} наблюдений; {row['period_start']} — {row['period_end']}"
               for row in display]
    headline = (f"Рейтинг построен по {len(rows)} постам; лидер: {rows[0]['station_name']} "
                f"({rows[0]['observation_count']} наблюдений)." if rows and task.semantic_type.endswith("RANKING")
                else f"Найдено {len(rows)} гидропостов с наблюдениями.")
    return _result(task, rows, sources=["vw_hydropost_observations"], headline=headline,
                   bullets=bullets, coverage={"station_count": len(rows)})


def _hydrology(task: Subtask, frame: QueryFrame) -> TaskResult:
    metric_map = {"discharge": "discharge", "water_level": "water_level", "inflow": "inflow",
                  "release": "release"}
    parameter = metric_map.get(task.metric or "")
    clauses = ["observation_date >= DATE '2024-01-01'"]
    if frame.years:
        clauses = [f"observation_date >= DATE '{min(frame.years)}-01-01'",
                   f"observation_date < DATE '{max(frame.years) + 1}-01-01'"]
    if parameter: clauses.append(f"parameter_name = '{parameter}'")
    if "Иле" in frame.entities: clauses.append("LOWER(water_object_name) IN ('иле','или','іле','ili')")
    where = " AND ".join(clauses)
    if task.semantic_type == "HYDROLOGY_TEMPORAL":
        rows = _sql(f"""
            SELECT DATE_TRUNC('month', observation_date)::date month_start, parameter_name, unit,
                   COUNT(*) FILTER (WHERE value_numeric IS NOT NULL) observation_count,
                   COUNT(DISTINCT entity_id) station_count, AVG(value_numeric) average_value,
                   MIN(value_numeric) minimum_value, MAX(value_numeric) maximum_value
            FROM vw_hydropost_observations WHERE {where}
            GROUP BY DATE_TRUNC('month', observation_date), parameter_name, unit
            ORDER BY month_start, parameter_name
        """, 120)
        bullets = [f"**{r['month_start']} {r['parameter_name']}**: avg={round(float(r['average_value']), 2) if r.get('average_value') is not None else '—'} "
                   f"{r.get('unit') or ''}; n={r['observation_count']}; постов={r['station_count']}" for r in rows]
    else:
        rows = _sql(f"""
            SELECT parameter_name, unit, COUNT(*) observation_count,
                   COUNT(DISTINCT entity_id) station_count, MIN(observation_date) period_start,
                   MAX(observation_date) period_end, AVG(value_numeric) average_value,
                   MIN(value_numeric) minimum_value, MAX(value_numeric) maximum_value
            FROM vw_hydropost_observations WHERE {where}
            GROUP BY parameter_name, unit ORDER BY observation_count DESC
        """, 80)
        bullets = [f"**{r['parameter_name']}**: {r['observation_count']} записей, {r['station_count']} постов; "
                   f"{r['period_start']} — {r['period_end']}; unit={r.get('unit') or 'не задана'}" for r in rows]
    return _result(task, rows, sources=["vw_hydropost_observations"],
                   headline=f"Извлечено {sum(int(r.get('observation_count') or 0) for r in rows)} наблюдений в {len(rows)} агрегатах.",
                   bullets=bullets, coverage={"aggregate_rows": len(rows)},
                   units=sorted({str(r.get("unit")) for r in rows if r.get("unit")}))


def _analytics(task: Subtask, frame: QueryFrame) -> TaskResult:
    closure = _sql("""
        SELECT hpp_name, related_station_count, confirmed_river_count,
               stations_with_2024_plus_observations, hydrology_period_start, hydrology_period_end,
               has_quarterly_generation_2024_plus, has_annual_generation_2024_plus,
               hydrology_link_blocker
        FROM vw_hpp_hydrology_closure
        ORDER BY related_station_count DESC, hpp_name
    """, 120)
    associations = _sql("""
        SELECT DISTINCT hpp_name, station_name, parameter_name, paired_quarter_count,
               pearson_correlation, period_start, period_end
        FROM vw_hpp_hydrology_quarterly_association
        ORDER BY paired_quarter_count DESC NULLS LAST
    """, 80)
    paired = _sql("""
        SELECT COUNT(*) FILTER (
                 WHERE generation_value IS NOT NULL AND validated_hydrology_value_mean IS NOT NULL
               ) paired_quarter_rows,
               COUNT(DISTINCT hpp_name) FILTER (
                 WHERE generation_value IS NOT NULL AND validated_hydrology_value_mean IS NOT NULL
               ) hpp_with_paired_quarters,
               COUNT(*) FILTER (WHERE generation_value IS NOT NULL) rows_with_generation,
               COUNT(*) FILTER (WHERE validated_hydrology_value_mean IS NOT NULL) rows_with_valid_hydrology
        FROM vw_hpp_hydrology_quarterly
    """, 5)
    valid = [r for r in associations if r.get("pearson_correlation") is not None and int(r.get("paired_quarter_count") or 0) >= 4]
    rows = [dict(row, fact_type="hpp_hydrology_coverage") for row in closure]
    rows.extend(dict(row, fact_type="statistical_association") for row in associations)
    if paired:
        rows.append(dict(paired[0], fact_type="paired_quarter_coverage"))
    bullets = [
        f"**{r['hpp_name']}**: связанных постов={r.get('related_station_count')}; "
        f"подтверждённых рек={r.get('confirmed_river_count')}; постов с наблюдениями 2024+="
        f"{r.get('stations_with_2024_plus_observations')}; quarterly generation="
        f"{r.get('has_quarterly_generation_2024_plus')}"
        for r in closure[:10]
    ]
    bullets.extend(
        f"**{r['hpp_name']} / {r['station_name']}**: сопоставленных кварталов="
        f"{r['paired_quarter_count']}; Pearson={r.get('pearson_correlation')}"
        for r in associations[:10]
    )
    pair_coverage = paired[0] if paired else {}
    headline = (
        f"Топология описана для {sum(int(r.get('related_station_count') or 0) > 0 for r in closure)} ГЭС; "
        f"сопоставимых generation–hydrology квартальных строк: {pair_coverage.get('paired_quarter_rows', 0)}; "
        f"валидных корреляций (минимум 4 пары): {len(valid)}."
    )
    return _result(task, rows, sources=["vw_hpp_hydrology_closure", "vw_hpp_hydrology_quarterly",
                                        "vw_hpp_hydrology_quarterly_association"],
                   headline=headline, bullets=bullets,
                   coverage={"valid_associations": len(valid), "minimum_pairs": 4,
                             **pair_coverage, "hpp_closure_rows": len(closure)},
                   limitations=["Ассоциация не является доказательством причинности."])


def _dataset(task: Subtask, frame: QueryFrame) -> TaskResult:
    snapshot, obs = platform_snapshot(), observation_stats()
    dwh, graph = snapshot.get("dwh") or {}, snapshot.get("graph") or {}
    counts, views = dwh.get("counts") or {}, dwh.get("view_counts") or {}
    rows = [{"tables": dwh.get("tables"), "views": dwh.get("views"),
             "entities": counts.get("dim_entity"), "stations": counts.get("dim_hydrological_station"),
             "energy_facilities": counts.get("dim_energy_facility"), "observations": counts.get("fact_observation"),
             "semantic_triples": graph.get("semantic_triples"), "provenance_triples": graph.get("provenance_triples")}]
    r = rows[0]
    bullets = [f"Таблицы/views: {r['tables']}/{r['views']}", f"Канонические сущности: {r['entities']}",
               f"Гидропосты: {r['stations']}; энергетические объекты: {r['energy_facilities']}",
               f"Наблюдения: {r['observations']}",
               f"KG: semantic={r['semantic_triples']}, provenance={r['provenance_triples']}",
               f"Бассейновые entities/observations: {views.get('vw_hydro_scope_entities')}/{views.get('vw_hydro_scope_observations')}"]
    return _result(task, rows, sources=["PostgreSQL catalog", "GraphDB named graphs"],
                   headline="Live-профиль DWH/KG сформирован.", bullets=bullets,
                   coverage={"dwh_status": dwh.get("status"), "graph_status": graph.get("status")})


def _provenance(task: Subtask, frame: QueryFrame) -> TaskResult:
    rows = _sql("SELECT source_name, source_type, base_url FROM dim_source ORDER BY source_name", 120)
    counts = _sql("SELECT COUNT(*) provenance_rows, COUNT(DISTINCT canonical_fact_id) facts_with_provenance FROM fact_provenance", 5)
    bullets = [f"**{r['source_name']}** — {r.get('source_type') or 'тип не указан'}; {r.get('base_url') or 'URL не указан'}" for r in rows]
    headline = f"Источников: {len(rows)}; provenance rows: {(counts[0].get('provenance_rows') if counts else 0)}."
    return _result(task, rows, sources=["dim_source", "fact_provenance"], headline=headline,
                   bullets=bullets, coverage=counts[0] if counts else {})


def _units(task: Subtask, frame: QueryFrame) -> TaskResult:
    if task.metric == "generation":
        sql = """
            SELECT 'generation' metric, generation_unit unit, unit_status,
                   COUNT(*) record_count, MIN(year)::text period_start, MAX(year)::text period_end
            FROM vw_hydropower_generation_registry
            GROUP BY generation_unit, unit_status ORDER BY unit
        """
    elif task.metric:
        metric = str(task.metric).replace("'", "''")
        sql = f"""
            SELECT parameter_name metric, unit, 'SOURCE_OR_CANONICAL' unit_status,
                   COUNT(*) record_count, MIN(observation_date)::text period_start,
                   MAX(observation_date)::text period_end
            FROM vw_hydropost_observations WHERE parameter_name = '{metric}'
            GROUP BY parameter_name, unit ORDER BY unit
        """
    else:
        sql = """
            SELECT 'generation' metric, generation_unit unit, unit_status,
                   COUNT(*) record_count, MIN(year)::text period_start, MAX(year)::text period_end
            FROM vw_hydropower_generation_registry GROUP BY generation_unit, unit_status
            UNION ALL
            SELECT parameter_name, unit, 'SOURCE_OR_CANONICAL', COUNT(*),
                   MIN(observation_date)::text, MAX(observation_date)::text
            FROM vw_hydropost_observations GROUP BY parameter_name, unit ORDER BY metric, unit
        """
    rows = _sql(sql, 80)
    bullets = [f"**{r['metric']}**: {r.get('unit') or 'не указана'}; status={r.get('unit_status')}; "
               f"n={r['record_count']}; {r.get('period_start')} — {r.get('period_end')}" for r in rows]
    return _result(task, rows, sources=["vw_hydropower_generation_registry", "vw_hydropost_observations"],
                   headline="Единицы показателей извлечены раздельно; неизвестная единица не подменена.",
                   bullets=bullets, units=sorted({str(r.get("unit")) for r in rows if r.get("unit")}))


def _tariffs(task: Subtask, frame: QueryFrame) -> TaskResult:
    rows = _sql("SELECT station_name, tariff_value, tariff_value_raw, tariff_unit, unit_status, source_name "
                "FROM vw_hydropower_tariff_registry ORDER BY station_name", 120)
    bullets = [f"**{r['station_name']}**: {r.get('tariff_value_raw') or r.get('tariff_value')}; "
               f"unit={r.get('tariff_unit') or 'не указана'} [{r.get('unit_status')}]" for r in rows]
    return _result(task, rows, sources=["vw_hydropower_tariff_registry"],
                   headline=f"Найдено {len(rows)} тарифных фактов.", bullets=bullets,
                   units=sorted({str(r.get("tariff_unit")) for r in rows if r.get("tariff_unit")}))


def _workforce(task: Subtask, frame: QueryFrame) -> TaskResult:
    rows = _sql("SELECT station_name, female_jobs, male_jobs, total_jobs, total_jobs_derivation, source_name "
                "FROM vw_hydropower_workforce_registry ORDER BY station_name", 120)
    bullets = [f"**{r['station_name']}**: рабочих мест={r.get('total_jobs')}; "
               f"женские={r.get('female_jobs')}; мужские={r.get('male_jobs')}" for r in rows]
    return _result(task, rows, sources=["vw_hydropower_workforce_registry"],
                   headline=f"Найдено {len(rows)} workforce-фактов (рабочие места, не headcount).",
                   bullets=bullets)


def _water_quality(task: Subtask, frame: QueryFrame) -> TaskResult:
    rows = _sql("""
        SELECT p.parameter_name, COALESCE(o.unit, p.canonical_unit) unit,
               COUNT(*) observation_count, COUNT(DISTINCT o.entity_id) station_count,
               MIN(o.observation_date) period_start, MAX(o.observation_date) period_end
        FROM fact_observation o JOIN dim_parameter p ON p.parameter_id=o.parameter_id
        WHERE p.parameter_name NOT IN ('critical_level','discharge','water_level','water_level_change','water_state')
          AND o.observation_date >= DATE '2024-01-01'
        GROUP BY p.parameter_name, COALESCE(o.unit, p.canonical_unit)
        ORDER BY observation_count DESC, p.parameter_name
    """, 120)
    bullets = [f"**{r['parameter_name']}**: {r['observation_count']} записей; "
               f"{r['station_count']} объектов; unit={r.get('unit') or 'не указана'}; "
               f"{r['period_start']} — {r['period_end']}" for r in rows]
    return _result(task, rows, sources=["fact_observation", "dim_parameter"],
                   headline=f"Канонический non-core hydrology/quality слой содержит {len(rows)} групп параметров.",
                   bullets=bullets,
                   limitations=["Параметр считается quality-layer только после canonical validation; candidate rows сюда не включены."])


def _spatial(task: Subtask, frame: QueryFrame) -> TaskResult:
    rows = _sql("""
        SELECT 'hydrological_station' entity_type, COUNT(*) total,
               COUNT(*) FILTER (WHERE latitude IS NOT NULL AND longitude IS NOT NULL) with_coordinates
        FROM dim_hydrological_station
        UNION ALL
        SELECT 'hydropower_plant', COUNT(*),
               COUNT(*) FILTER (WHERE latitude IS NOT NULL AND longitude IS NOT NULL)
        FROM dim_energy_facility WHERE facility_type='hydropower_plant'
    """, 10)
    bullets = [f"**{r['entity_type']}**: {r['with_coordinates']} из {r['total']} с координатами" for r in rows]
    return _result(task, rows, sources=["dim_hydrological_station", "dim_energy_facility"],
                   headline="Проверено координатное покрытие прикладных point-объектов.", bullets=bullets)


def _eo(task: Subtask, frame: QueryFrame) -> TaskResult:
    from backend.source_inventory import source_inventory

    source = next((item for item in source_inventory() if item.get("source_id") == "copernicus"), None)
    rows = [source] if source else []
    metrics = (source or {}).get("eo_metrics") or {}
    bullets = [
        f"Статус каталога: {(source or {}).get('status') or 'не указан'}.",
        f"Raw catalog assets: {(source or {}).get('raw_assets', 0)}; EO-ready entities: {metrics.get('eo_ready_entities', 0)}.",
        f"Basin AOI assets: {metrics.get('basin_aoi_assets', 0)}.",
    ] if source else []
    return _result(task, rows, sources=["Copernicus source registry", "EO artifact registry"],
                   headline="Проверено зарегистрированное EO-покрытие Copernicus.", bullets=bullets,
                   coverage=metrics, limitations=["EO catalog coverage не означает наличие временного ряда для каждого объекта."])


def _gaps(task: Subtask, frame: QueryFrame) -> TaskResult:
    rows = _sql("""
        SELECT
          (SELECT COUNT(*) FROM dim_energy_facility WHERE facility_type='hydropower_plant') hpp_total,
          (SELECT COUNT(*) FROM vw_hydropower_topology WHERE river_name IS NOT NULL) hpp_with_river,
          (SELECT COUNT(*) FROM dim_hydrological_station) station_total,
          (SELECT COUNT(DISTINCT entity_id) FROM vw_hydropost_observations) stations_with_observations,
          (SELECT COUNT(*) FROM vw_hpp_hydrology_quarterly_association
             WHERE pearson_correlation IS NOT NULL AND paired_quarter_count >= 4) valid_associations
    """, 5)
    bullets = []
    if rows:
        r = rows[0]
        bullets = [f"ГЭС с подтверждённой рекой: {r['hpp_with_river']} из {r['hpp_total']}",
                   f"Посты с наблюдениями: {r['stations_with_observations']} из {r['station_total']}",
                   f"Валидные HPP–hydrology associations: {r['valid_associations']}"]
    return _result(task, rows, sources=["canonical DWH coverage views"],
                   headline="Ключевые evidence gaps рассчитаны детерминированно.", bullets=bullets)


def _forecast(task: Subtask, frame: QueryFrame) -> TaskResult:
    from backend.weather.service import forecast_capabilities

    capabilities = forecast_capabilities()
    rows: list[dict[str, Any]] = []
    for model in capabilities.get("models") or []:
        for run in model.get("runs") or []:
            rows.append({
                "model_id": model.get("model_id"),
                "provider": model.get("provider"),
                "run_id": run.get("run_id"),
                "run_time": run.get("run_time"),
                "available_to": run.get("available_to"),
                "variables": run.get("variables") or [],
                "freshness": run.get("freshness") or {},
            })
    bullets = [
        f"{row['model_id']}: run {row['run_id']}, valid through {row['available_to']}"
        for row in rows[:20]
    ]
    stale = sum(bool(row.get("freshness", {}).get("stale")) for row in rows)
    return _result(
        task, rows, sources=["forecast capability catalog", "fact_forecast_artifact"],
        headline=f"Discovered {len(rows)} bounded forecast runs.", bullets=bullets,
        coverage={"run_count": len(rows), "stale_run_count": stale},
        limitations=["Forecasts are model outputs, not observations."],
    )


EXECUTORS: dict[str, Callable[[Subtask, QueryFrame], TaskResult]] = {
    "DATASET_PROFILE": _dataset,
    "HPP_LIST": _hpp_list,
    "HPP_CAPACITY_RANKING": _hpp_capacity,
    "QUARTERLY_GENERATION_COMPARISON": _quarterly_generation,
    "HPP_RIVER_RELATIONS": _hpp_relation,
    "HPP_RESERVOIR_RELATIONS": _hpp_relation,
    "WATER_OBJECT_INVENTORY": _water_objects,
    "STATION_INVENTORY": _stations,
    "STATION_OBSERVATION_RANKING": _stations,
    "HYDROLOGY_SUMMARY": _hydrology,
    "HYDROLOGY_TEMPORAL": _hydrology,
    "HPP_HYDROLOGY_ANALYTICS": _analytics,
    "SOURCE_PROVENANCE": _provenance,
    "UNIT_SUMMARY": _units,
    "HPP_TARIFF_SUMMARY": _tariffs,
    "HPP_WORKFORCE_SUMMARY": _workforce,
    "WATER_QUALITY_SUMMARY": _water_quality,
    "SPATIAL_COVERAGE": _spatial,
    "EO_COVERAGE": _eo,
    "FORECAST_CAPABILITIES": _forecast,
    "PLATFORM_GAPS": _gaps,
    "CATALOG_AWARE_SUMMARY": _dataset,
}


def execute(frame: QueryFrame, tasks: list[Subtask]) -> list[TaskResult]:
    results = []
    for task in tasks:
        executor = EXECUTORS.get(task.semantic_type)
        if executor is None:
            results.append(TaskResult(task.task_id, "FAILED", task.semantic_type, [], 0, {}, [], [],
                                      {"headline": "Нет executor для подзадачи.", "bullets": [],
                                       "limitations": ["EXECUTOR_NOT_REGISTERED"]},
                                      ["EXECUTOR_NOT_REGISTERED"], "EXECUTOR_NOT_REGISTERED"))
            continue
        try:
            results.append(executor(task, frame))
        except Exception as exc:
            results.append(TaskResult(task.task_id, "FAILED", task.semantic_type, [], 0, {}, [], [],
                                      {"headline": "Подзадачу не удалось выполнить.", "bullets": [],
                                       "limitations": [type(exc).__name__]},
                                      ["RETRIEVAL_FAILED"], type(exc).__name__))
    return results


def render(frame: QueryFrame, tasks: list[Subtask], results: list[TaskResult]) -> str:
    lines = ["# Фактический ответ", ""]
    for task, result in zip(tasks, results):
        title = task.semantic_type.replace("_", " ").title()
        lines += [f"## {title}", "", str(result.human_summary.get("headline") or ""), ""]
        for bullet in result.human_summary.get("bullets") or []:
            lines.append(f"- {bullet}")
        if not result.rows and result.status != "FAILED":
            lines.append("- После проверки профильного authoritative view релевантные строки не найдены.")
        lines.append("")
    lines += ["# Технические детали", "", "## Выполненные подзадачи", ""]
    for task, result in zip(tasks, results):
        lines.append(f"- **{task.task_id} {task.semantic_type}**: {result.status}; rows={result.row_count}; "
                     f"sources={', '.join(result.source_refs) or 'none'}.")
    limitations = [item for result in results for item in (result.human_summary.get("limitations") or [])]
    lines += ["", "## Coverage и ограничения", ""]
    if limitations:
        lines.extend(f"- {item}" for item in dict.fromkeys(limitations))
    else:
        lines.append("- Все запрошенные подзадачи получили структурированный результат.")
    return "\n".join(lines).strip()


ROUTE_RULES: tuple[tuple[tuple[str, ...], tuple[str, ...], str | None, str], ...] = (
    (("dataset", "platform", "knowledge_graph"), ("DATASET_PROFILE", "OVERVIEW", "DESCRIBE", "COUNT", "COVERAGE"), None, "DATASET_PROFILE"),
    (("dataset", "platform"), ("GAP_ANALYSIS",), None, "PLATFORM_GAPS"),
    (("hpp",), ("LIST", "COUNT", "SEARCH", "FILTER", "DESCRIBE", "OVERVIEW"), None, "HPP_LIST"),
    (("hpp", "capacity"), ("RANK", "MAX", "MIN", "AVG"), "capacity", "HPP_CAPACITY_RANKING"),
    (("generation",), ("LIST", "DESCRIBE", "COUNT", "AVG", "MIN", "MAX", "SUM", "AGGREGATE", "GROUP_BY", "COMPARE", "TREND", "TIME_SERIES", "COVERAGE"), None, "QUARTERLY_GENERATION_COMPARISON"),
    (("river", "lake", "reservoir"), ("LIST", "COUNT", "SEARCH", "FILTER", "DESCRIBE", "OVERVIEW"), None, "WATER_OBJECT_INVENTORY"),
    (("hpp",), ("RELATION", "TOPOLOGY"), None, "HPP_RIVER_RELATIONS"),
    (("hydrological_station",), ("LIST", "COUNT", "SEARCH", "FILTER", "DESCRIBE"), None, "STATION_INVENTORY"),
    (("hydrological_station",), ("RANK", "MAX", "MIN", "COVERAGE"), "observation_count", "STATION_OBSERVATION_RANKING"),
    (("hydrology_observation",), ("TREND", "TIME_SERIES", "COMPARE", "GROUP_BY"), None, "HYDROLOGY_TEMPORAL"),
    (("hydrology_observation",), ("LIST", "COUNT", "SEARCH", "FILTER", "DESCRIBE", "AVG", "MIN", "MAX", "AGGREGATE", "COVERAGE", "OVERVIEW"), None, "HYDROLOGY_SUMMARY"),
    (("hpp_hydrology",), ("STATISTICAL_ASSOCIATION", "IMPACT_ANALYSIS", "RELATION", "TOPOLOGY", "DESCRIBE", "COVERAGE"), None, "HPP_HYDROLOGY_ANALYTICS"),
    (("source", "document"), ("LIST", "COUNT", "DESCRIBE", "PROVENANCE", "COVERAGE", "SEARCH"), None, "SOURCE_PROVENANCE"),
    (("gis",), ("SPATIAL_LOOKUP", "SPATIAL_RELATION", "COVERAGE", "OVERVIEW"), None, "SPATIAL_COVERAGE"),
    (("tariff",), ("LIST", "DESCRIBE", "AVG", "MIN", "MAX", "COVERAGE"), None, "HPP_TARIFF_SUMMARY"),
    (("workforce",), ("LIST", "DESCRIBE", "SUM", "AVG", "COVERAGE"), None, "HPP_WORKFORCE_SUMMARY"),
    (("water_quality",), ("LIST", "DESCRIBE", "COUNT", "AVG", "MIN", "MAX", "TREND", "TIME_SERIES", "COVERAGE", "OVERVIEW"), None, "WATER_QUALITY_SUMMARY"),
    (("generation", "hydrology_observation"), ("UNIT",), None, "UNIT_SUMMARY"),
    (("eo",), ("EO_LOOKUP", "LIST", "COUNT", "COVERAGE", "OVERVIEW"), None, "EO_COVERAGE"),
    (("forecast",), ("FORECAST", "LIST", "DESCRIBE", "COVERAGE", "OVERVIEW"), None, "FORECAST_CAPABILITIES"),
)


def _route_semantic_type(subject: str, operation: str, metric: str | None,
                         relation: str | None = None) -> str | None:
    if metric == "tariff":
        return "HPP_TARIFF_SUMMARY"
    if metric == "workforce":
        return "HPP_WORKFORCE_SUMMARY"
    if metric == "water_quality":
        return "WATER_QUALITY_SUMMARY"
    if subject == "hpp" and operation in {"RELATION", "TOPOLOGY"} and relation == "USES_RESERVOIR":
        return "HPP_RESERVOIR_RELATIONS"
    if subject == "reservoir" and operation in {"RELATION", "TOPOLOGY"} and relation == "USES_RESERVOIR":
        return "HPP_RESERVOIR_RELATIONS"
    for subjects, operations, required_metric, semantic_type in ROUTE_RULES:
        if subject in subjects and operation in operations and (required_metric is None or metric == required_metric):
            return semantic_type
    # Units are a presentation operation spanning registered metrics, not a
    # user-phrase route.  The planner commonly expresses it as DESCRIBE.
    if operation == "DESCRIBE" and metric in {"generation", "discharge", "water_level", "inflow", "release"}:
        return "UNIT_SUMMARY"
    return None


def _frame_from_plan(question: str, plan: Any, planned_tasks: list[Any]) -> QueryFrame:
    years: set[int] = set()
    ranges = [plan.time_range] + [task.time_range for task in planned_tasks]
    for value in ranges:
        if not value:
            continue
        for edge in (value.get("start"), value.get("end")):
            if edge:
                years.add(date.fromisoformat(str(edge)).year)
    entities = tuple(item.surface for item in plan.entities)
    return QueryFrame(
        question=question,
        normalized=" ".join(question.casefold().replace("ё", "е").split()),
        domains=tuple(item.upper() for item in plan.domains),
        operations=tuple(task.operation for task in planned_tasks),
        metrics=tuple(sorted({task.metric for task in planned_tasks if task.metric})),
        years=tuple(sorted(years)), quarters=(), entities=entities,
    )


def _internal_tasks(planned_tasks: list[Any]) -> tuple[list[Subtask], list[dict[str, Any]]]:
    tasks: list[Subtask] = []
    unresolved: list[dict[str, Any]] = []
    subject_filters: dict[str, tuple[dict[str, Any], ...]] = {}
    seen_routes: set[tuple[Any, ...]] = set()
    for item in planned_tasks:
        semantic_type = _route_semantic_type(item.subject, item.operation, item.metric, item.relation)
        if semantic_type is None:
            unresolved.append({"task_id": item.id, "subject": item.subject,
                               "operation": item.operation, "metric": item.metric,
                               "reason": "NO_REGISTERED_ROUTE"})
            continue
        filters = tuple(item.filters) or subject_filters.get(item.subject, ())
        if filters:
            subject_filters[item.subject] = filters
        route_key = (
            semantic_type, item.metric,
            tuple((entry.get("field"), entry.get("operator"), str(entry.get("value"))) for entry in filters),
            str(item.time_range), item.limit,
        )
        if route_key in seen_routes:
            continue
        seen_routes.add(route_key)
        tasks.append(Subtask(item.id, semantic_type, item.operation, item.subject, item.metric,
                             filters, item.time_range, item.limit))
    return tasks, unresolved


def _postcondition(task: Subtask, result: TaskResult) -> dict[str, Any]:
    if result.status == "FAILED":
        return {"passed": False, "reason": result.error or "RETRIEVAL_FAILED"}
    if result.status == "EMPTY":
        return {"passed": False, "reason": "RETRIEVAL_EMPTY"}
    if task.operation in {"LIST", "SEARCH", "FILTER", "DESCRIBE", "OVERVIEW", "DATASET_PROFILE"}:
        passed = bool(result.rows)
    elif task.operation in {"RANK", "MAX", "MIN"}:
        passed = bool(result.rows) and result.row_count > 0
    elif task.operation in {"RELATION", "TOPOLOGY"}:
        passed = bool(result.rows)
    elif task.operation in {"COMPARE", "TREND", "TIME_SERIES"}:
        passed = result.row_count >= 1
    elif task.operation == "STATISTICAL_ASSOCIATION":
        passed = "valid_associations" in result.coverage
    elif task.operation == "IMPACT_ANALYSIS":
        # Retrieval may validly demonstrate insufficiency; useful topology,
        # pairing counts and metrics still form a successful factual result.
        passed = bool(result.rows)
    else:
        passed = bool(result.rows)
    return {"passed": passed, "reason": None if passed else "POSTCONDITION_FAILED"}


def _answer_body(results: list[TaskResult], llm_lead: str | None) -> str:
    lines = ["# Ответ", ""]
    if llm_lead:
        lines.extend([llm_lead, ""])
    for result in results:
        headline = str(result.human_summary.get("headline") or "").strip()
        if headline:
            lines.extend([headline, ""])
        for bullet in result.human_summary.get("bullets") or []:
            lines.append(f"- {bullet}")
        if result.human_summary.get("bullets"):
            lines.append("")
    limitations = list(dict.fromkeys(
        limitation for result in results for limitation in result.limitations if limitation
    ))
    if limitations:
        lines.extend(["# Ограничения", ""])
        lines.extend(f"- {item}" for item in limitations)
    return "\n".join(lines).strip()


def answer(question: str) -> dict[str, Any] | None:
    from .semantic_planner import (
        PlanValidationError, plan_with_local_llm, request_followup,
        synthesize_from_facts,
    )

    try:
        plan, planner_meta = plan_with_local_llm(question)
    except Exception as exc:
        # Planner failure is explicit and never grants execution rights.  The
        # legacy phrase router is intentionally not used as an answer gate.
        return {
            "report": "# Ответ\n\nНе удалось построить безопасный план поиска данных. Повторите запрос.",
            "decision_state": "PARTIAL",
            "demand": {"intent": "SEMANTIC_RESEARCH", "subtasks": []},
            "evidence": {"semantic_tasks": []},
            "metadata": {"error_class": "PLANNER_FAILED", "error": type(exc).__name__},
        }
    if not plan.in_domain:
        return None

    planned_tasks = list(plan.subtasks)
    internal, unresolved = _internal_tasks(planned_tasks)
    frame = _frame_from_plan(question, plan, planned_tasks)
    results = execute(frame, internal)
    rounds = [{"round": 1, "task_ids": [task.task_id for task in internal]}]

    broad_research = any(task.operation in {"OVERVIEW", "IMPACT_ANALYSIS", "GAP_ANALYSIS"} for task in planned_tasks)
    needs_recovery = broad_research or bool(unresolved) or any(result.status != "SUCCESS" for result in results)
    if needs_recovery:
        for round_number in range(2, 4):
            try:
                done, additions, followup_meta = request_followup(
                    question, plan, [item.to_dict() for item in results], round_number=round_number,
                )
            except Exception as exc:
                rounds.append({"round": round_number, "error": type(exc).__name__})
                break
            rounds.append({"round": round_number, "done": done,
                           "task_ids": [task.id for task in additions], "planner": followup_meta})
            if done or not additions:
                break
            planned_tasks.extend(additions)
            new_internal, new_unresolved = _internal_tasks(list(additions))
            unresolved.extend(new_unresolved)
            if not new_internal:
                break
            frame = _frame_from_plan(question, plan, planned_tasks)
            new_results = execute(frame, new_internal)
            internal.extend(new_internal)
            results.extend(new_results)
            if all(result.status == "SUCCESS" for result in new_results):
                break

    postconditions = {
        task.task_id: _postcondition(task, result) for task, result in zip(internal, results)
    }
    successful = [result for task, result in zip(internal, results)
                  if _postcondition(task, result)["passed"]]
    decision = "ANSWER" if internal and len(successful) == len(internal) and not unresolved else "PARTIAL"
    serialized_results = [result.to_dict() for result in results]
    llm_lead, synthesis_meta = synthesize_from_facts(question, serialized_results, decision)
    return {
        "report": _answer_body(results, llm_lead),
        "decision_state": decision,
        "demand": {"intent": "SEMANTIC_RESEARCH", "subtasks": [asdict(task) for task in planned_tasks]},
        "evidence": {"semantic_tasks": serialized_results},
        "metadata": {
            "retrieval": "llm_planned_catalog_executor_v1",
            "planner": {**planner_meta, "validated_plan": plan.public_dict()},
            "rounds": rounds,
            "selected_routes": [asdict(task) for task in internal],
            "unresolved_routes": unresolved,
            "postconditions": postconditions,
            "synthesis": synthesis_meta,
            "claim_validation": "normalized_fact_projection_and_alias_validation",
            "task_count": len(planned_tasks),
            "successful_task_count": len(successful),
        },
    }
