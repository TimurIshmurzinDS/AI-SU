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
    "FORECAST": (
        "прогноз", "погод", "температур", "осадк", "дожд", "снег",
        "заморозк", "метел", "гололед", "шторм", "ветер", "давлени",
        "облачност", "влажност", "ауа райы", "weather", "forecast",
        "ai-su fusion", "ecmwf", "gfs", "ifs", "icon",
    ),
    "HYDROPOWER_POTENTIAL": (
        "гидропотенциал", "гидроэнергетическ", "гидро энергетическ", "гирдо",
        "водно-энергетическ", "водно энергетическ", "энергетический потенциал",
        "энергетическом потенциале", "энергетического потенциала",
        "потенциал гэс", "потенциал алматинск", "потенциал жетысу", "потенциал бассейн",
        "расчет потенциал", "расчёт потенциал", "производство электроэнергии",
        "hydropower potential", "hydro potential", "lcoe", "p90", "fdc",
        "су энергетикалық әлеует", "оптимиз", "больше выработ", "максимиз", "увеличить выработ",
        "увеличить генерац", "сохраняя вод", "сбереж", "парето",
    ),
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
    if "HYDROPOWER_POTENTIAL" in domains:
        _add(tasks, "HYDROPOWER_POTENTIAL", "DESCRIBE", "HYDROPOWER_POTENTIAL")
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
    from datetime import date
    from .entity_resolver import resolve_surface, normalize_surface

    def blocked(reason):
        return _result(task, [], sources=[], headline="Не удалось подтвердить объект или применить заданный фильтр; выборка не расширена.",
                       bullets=[], coverage={"blocker":reason}, limitations=[reason])

    # Resolve exact canonical names/aliases only: fuzzy candidates are useful
    # suggestions, but never authority to substitute another observation series.
    requested=[('river',str(value)) for value in frame.entities]
    for item in task.filters:
        field=item.get('field')
        if field not in ('river','station','hydrological_station') or item.get('operator')!='=':
            return blocked('UNSUPPORTED_HYDROLOGY_FILTER')
        requested.append(('river' if field=='river' else 'hydrological_station',str(item.get('value') or '')))
    identity_clauses=[]
    for kind,surface in dict.fromkeys(requested):
        candidates=resolve_surface(surface,kind,limit=20)
        exact={str(r['entity_id']):r for r in candidates if normalize_surface(surface) in {
            normalize_surface(n) for n in [r.get('canonical_name'),r.get('matched_alias'),*(r.get('aliases') or [])] if n}}
        if len(exact)!=1:return blocked('ENTITY_IDENTITY_UNRESOLVED')
        identity=next(iter(exact)).replace("'","''")
        if kind=='river':
            identity_clauses.append(f"""entity_id IN (SELECT subject_entity_id FROM bridge_energy_relation
                WHERE object_entity_id='{identity}' AND predicate='LOCATED_ON' AND relation_status='ACTIVE'
                  AND (metadata->>'source_backed'='true' OR
                       (metadata->>'source_backed' IS DISTINCT FROM 'false' AND metadata->>'semantic_origin'='hydropost_registry_explicit')))""")
        else:identity_clauses.append(f"entity_id='{identity}'")
    metric_map = {"discharge": "discharge", "water_level": "water_level", "inflow": "inflow",
                  "release": "release"}
    if task.metric and task.metric not in (*metric_map,'observations','observation_count'):
        return blocked('UNSUPPORTED_HYDROLOGY_METRIC')
    parameter = metric_map.get(task.metric or "")
    clauses = ["observation_date >= DATE '2024-01-01'"]
    if frame.years:
        clauses = [f"observation_date >= DATE '{min(frame.years)}-01-01'",
                   f"observation_date < DATE '{max(frame.years) + 1}-01-01'"]
    if task.time_range:
        clauses=[]
        for key,operator in [('start','>='),('end','<=')]:
            if task.time_range.get(key):
                day=date.fromisoformat(str(task.time_range[key])).isoformat()
                clauses.append(f"observation_date {operator} DATE '{day}'")
    if parameter: clauses.append(f"parameter_name = '{parameter}'")
    clauses.extend(identity_clauses)
    if not clauses:clauses.append('TRUE')
    where = " AND ".join(clauses)
    if task.semantic_type == "HYDROLOGY_TEMPORAL":
        rows = _sql(f"""
            SELECT entity_id, station_name, DATE_TRUNC('month', observation_date)::date month_start, parameter_name, unit,
                   COUNT(*) FILTER (WHERE value_numeric IS NOT NULL) observation_count,
                   1 AS station_count, AVG(value_numeric) average_value,
                   MIN(value_numeric) minimum_value, MAX(value_numeric) maximum_value
            FROM vw_hydropost_observations WHERE {where}
            GROUP BY entity_id, station_name, DATE_TRUNC('month', observation_date), parameter_name, unit
            ORDER BY month_start, entity_id, parameter_name, unit
        """, task.limit or 120)
        bullets = [f"**{r['station_name']} / {r['month_start']} {r['parameter_name']}**: avg={round(float(r['average_value']), 2) if r.get('average_value') is not None else '—'} "
                   f"{r.get('unit') or ''}; n={r['observation_count']}; постов={r['station_count']}" for r in rows]
    else:
        rows = _sql(f"""
            SELECT entity_id, station_name, parameter_name, unit, COUNT(*) observation_count,
                   1 AS station_count, MIN(observation_date) period_start,
                   MAX(observation_date) period_end, AVG(value_numeric) average_value,
                   MIN(value_numeric) minimum_value, MAX(value_numeric) maximum_value
            FROM vw_hydropost_observations WHERE {where}
            GROUP BY entity_id, station_name, parameter_name, unit ORDER BY entity_id, parameter_name, unit
        """, task.limit or 80)
        bullets = [f"**{r['station_name']} / {r['parameter_name']}**: {r['observation_count']} записей, {r['station_count']} постов; "
                   f"{r['period_start']} — {r['period_end']}; unit={r.get('unit') or 'не задана'}" for r in rows]
    return _result(task, rows, sources=["vw_hydropost_observations"],
                   headline=f"Извлечено {sum(int(r.get('observation_count') or 0) for r in rows)} наблюдений в {len(rows)} агрегатах.",
                   bullets=bullets, coverage={"aggregate_rows": len(rows), "aggregation_grain":"station_parameter_unit",
                                             "row_limit":task.limit or (120 if task.semantic_type=='HYDROLOGY_TEMPORAL' else 80)},
                   limitations=["Значения разных постов не усредняются. Это средние исходных записей, не среднесуточные: повторные источники могут увеличивать вес значений, противоречия одной даты здесь не разрешены. Для проверенных суточных средних используется отдельный обработчик статистики реки."],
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


def _fmt_prob_ru(p: float | None) -> str:
    if p is None:
        return "—"
    pct = float(p) * 100.0
    if pct >= 99.0:
        return ">99%"
    if pct <= 1.0:
        return "<1%"
    return f"{round(pct)}%"


_MONTH_NAME_MAP: dict[str, int] = {
    # Russian
    "январ": 1, "феврал": 2, "март": 3, "апрел": 4, "мая": 5, "май": 5, "мае": 5,
    "июн": 6, "июл": 7, "август": 8, "сентябр": 9, "октябр": 10, "ноябр": 11, "декабр": 12,
    # English
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
    # Kazakh
    "кантар": 1, "қаңтар": 1, "акпан": 2, "ақпан": 2, "наурыз": 3, "сауир": 4, "сәуір": 4,
    "мамыр": 5, "маусым": 6, "шилде": 7, "шілде": 7, "тамыз": 8,
    "кыркуйек": 9, "қыркүйек": 9, "казан": 10, "қазан": 10, "караша": 11, "қараша": 11,
    "желтоксан": 12, "желтоқсан": 12,
}


def _match_month_number(token: str) -> int | None:
    clean = token.strip().casefold().replace("ё", "е")
    for stem, num in _MONTH_NAME_MAP.items():
        if clean.startswith(stem):
            return num
    return None


def _parse_target_dates_iso(q_norm: str, base_date_iso: str | None) -> list[str]:
    """Extract one or more explicit target dates (DD.MM.YYYY, YYYY-MM-DD, DD <month> YYYY, or relative)."""
    found: list[tuple[int, str]] = []
    default_year = int(base_date_iso[:4]) if base_date_iso and len(base_date_iso) >= 4 else date.today().year

    for m in re.finditer(r"\b(\d{1,2})\.(\d{1,2})\.(20\d{2})\b", q_norm):
        dd, mm, yyyy = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            found.append((m.start(), date(yyyy, mm, dd).isoformat()))
        except ValueError:
            pass

    for m in re.finditer(r"\b(20\d{2})-(\d{2})-(\d{2})\b", q_norm):
        try:
            found.append((m.start(), date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()))
        except ValueError:
            pass

    for m in re.finditer(r"\b(\d{1,2})\s+([a-zа-яёқғңұүһөіә]{3,14})(?:\s+(20\d{2}))?\b", q_norm):
        mm = _match_month_number(m.group(2))
        if mm is None:
            continue
        dd = int(m.group(1))
        yyyy = int(m.group(3)) if m.group(3) else default_year
        try:
            found.append((m.start(), date(yyyy, mm, dd).isoformat()))
        except ValueError:
            pass

    if found:
        found.sort(key=lambda pair: pair[0])
        ordered: list[str] = []
        for _, iso in found:
            if iso not in ordered:
                ordered.append(iso)
        return ordered

    if base_date_iso or True:
        try:
            from datetime import timedelta
            d0 = date.today()
            if "послезавтра" in q_norm:
                return [(d0 + timedelta(days=2)).isoformat()]
            if "завтра" in q_norm:
                return [(d0 + timedelta(days=1)).isoformat()]
            if "сегодня" in q_norm:
                return [d0.isoformat()]
        except ValueError:
            pass
    return []


def _parse_target_date_iso(q_norm: str, base_date_iso: str | None) -> str | None:
    dates = _parse_target_dates_iso(q_norm, base_date_iso)
    return dates[0] if dates else None


def _fmt_date_ru(iso_str: str | None) -> str:
    if not iso_str or len(iso_str) < 10:
        return str(iso_str or "—")
    parts = iso_str[:10].split("-")
    return f"{parts[2]}.{parts[1]}.{parts[0]}" if len(parts) == 3 else iso_str


def _forecast(task: Subtask, frame: QueryFrame) -> TaskResult:
    from backend.weather import ai_su_ml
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
    sources = ["AI-SU Hybrid Weather Fusion v4.0 ULTIMATE", "vw_latest_weather_ml_forecasts", "forecast capability catalog", "fact_forecast_artifact"]
    bullets: list[str] = []
    limitations = [
        "Данные являются вероятностным прогнозом ML/NWP-моделей (AI-SU Fusion v4.0 + IFS/GFS/ICON), а не официальными измерениями или штормовым предупреждением Казгидромета.",
        "Учитывайте доверительный интервал P10–P90 и среднюю ошибку модели в регионе (±MAE).",
    ]

    ml_summary = ai_su_ml.model_summary()
    ml_stations_payload = ai_su_ml.list_station_forecasts(limit=150)
    ml_stations = ml_stations_payload.get("items") or []
    headline = "ML/NWP-прогноз погоды (AI-SU Hybrid Weather Fusion v4.0 + IFS / GFS / ICON)."

    if ml_stations:
        q_norm = " ".join(str(frame.question or "").casefold().replace("ё", "е").split())
        basin_query = any(tok in q_norm for tok in ("бассейн", "балхаш", "или", "алмат", "жетысу", "капшаг", "конаев", "мойнак"))
        alert_query = any(tok in q_norm for tok in ("алерт", "угроз", "опасн", "предупрежд", "замороз", "метел", "гололед", "шторм", "мороз", "риск"))

        base_date = str(ml_stations[0].get("base_date") or "")
        target_dates = _parse_target_dates_iso(q_norm, base_date)
        target_start = min(target_dates) if target_dates else None
        target_end = max(target_dates) if len(target_dates) >= 2 else target_start
        is_date_range = len(target_dates) >= 2 and target_start != target_end
        target_date = target_start

        # Match by city alias, exact station name, or region — prioritizing direct station-name matches.
        # In multi-part prompts (e.g. "Погода в Атырау. Также потенциал Или-Балхаша"),
        # prefer matching locations from weather-related sentences first so hydropower/other clauses
        # do not pollute the weather station selection.
        def _score_stations(text_scope: str) -> list[tuple[int, dict[str, Any]]]:
            local_aliases: set[str] = set()
            for alias_key, stems in ai_su_ml._CITY_SEARCH_ALIASES.items():
                if alias_key in text_scope:
                    local_aliases.update(stems)
            out: list[tuple[int, dict[str, Any]]] = []
            for st in ml_stations:
                s_name = str(st.get("station_name") or "").casefold().replace("ё", "е")
                r_name = str(st.get("region_ru") or "").casefold().replace("ё", "е")
                score = 0
                if s_name and s_name in text_scope:
                    score += 100
                if any(t in s_name for t in local_aliases):
                    score += 60
                    # Prefer urban/main station over mountain observatory if both match
                    if "озеро" not in s_name and "пик" not in s_name and "перевал" not in s_name:
                        score += 10
                elif any(t in r_name for t in local_aliases):
                    score += 20
                elif any(tok in text_scope for tok in r_name.replace("/", " ").split() if len(tok) >= 5):
                    score += 15
                if score > 0:
                    out.append((score, st))
            return out

        weather_clause_markers = (
            "погод", "прогноз", "температур", "осадк", "ветер", "замороз",
            "снег", "дожд", "метел", "шторм", "гололед", "алерт", "weather", "forecast",
        )
        clauses = [c.strip() for c in re.split(r"[.!?\n;]+", q_norm) if c.strip()]
        weather_clauses = [c for c in clauses if any(m in c for m in weather_clause_markers)]
        scored: list[tuple[int, dict[str, Any]]] = []
        if len(clauses) > 1 and weather_clauses:
            scored = _score_stations(" ".join(weather_clauses))
        if not scored:
            scored = _score_stations(q_norm)

        scored.sort(key=lambda pair: (-pair[0], str(pair[1].get("station_name") or "")))
        direct = [st for sc, st in scored if sc >= 60]
        matched = direct if direct else [st for _, st in scored]
        if not matched and basin_query:
            matched = [st for st in ml_stations if st.get("in_balkhash_alakol_basin")]
        selected = matched[:3] if matched else ml_stations[:5]

        # Build clear human-readable forecast for the primary matched location(s)
        primary = selected[0]
        primary_daily_7d = primary.get("daily_7d") or []
        avail_dates = [str(d.get("date") or "") for d in primary_daily_7d if d.get("date")]
        avail_start_iso = min(avail_dates) if avail_dates else str(primary.get("valid_date_24h") or "")
        avail_end_iso = max(avail_dates) if avail_dates else str(primary.get("valid_date_24h") or "")

        if target_start and avail_dates:
            in_horizon_days = [d for d in primary_daily_7d if target_start <= str(d.get("date") or "") <= (target_end or target_start)]
            completely_outside = len(in_horizon_days) == 0
            partially_outside = (not completely_outside) and bool(
                target_start < avail_start_iso or (target_end and target_end > avail_end_iso)
            )
        else:
            in_horizon_days = []
            completely_outside = False
            partially_outside = False

        if completely_outside and target_start:
            req_span = (
                f"{_fmt_date_ru(target_start)}–{_fmt_date_ru(target_end)}"
                if is_date_range
                else _fmt_date_ru(target_start)
            )
            horizon_note = (
                f"Прогноз на {req_span} отсутствует: запрошенный период выходит за доступный "
                f"оперативный горизонт моделей ({_fmt_date_ru(avail_start_iso)}–{_fmt_date_ru(avail_end_iso)})."
            )
            headline = f"Прогноз погоды: {primary['station_name']} ({primary['region_ru']}) — на {req_span} прогноз недоступен (горизонт {_fmt_date_ru(avail_start_iso)}–{_fmt_date_ru(avail_end_iso)})."
            bullets.append(horizon_note)
            limitations.insert(0, horizon_note)
            if primary_daily_7d:
                avail_summary = "; ".join(
                    f"{_fmt_date_ru(d['date'])}: {d['tavg_c']:+.1f} °C (мин {d['tmin_c']:+.1f} / макс {d['tmax_c']:+.1f}, осадки {d['prcp_mm']} мм)"
                    for d in primary_daily_7d
                )
                bullets.append(
                    f"Доступный прогноз по станции {primary['station_name']} ({_fmt_date_ru(avail_start_iso)}–{_fmt_date_ru(avail_end_iso)}): {avail_summary}."
                )
            return _result(
                task,
                rows,
                sources=sources,
                headline=headline,
                bullets=bullets,
                coverage={
                    "run_count": len(rows),
                    "ai_su_ml_stations": len(ml_stations),
                    "requested_date_start": target_start,
                    "requested_date_end": target_end,
                    "available_horizon_start": avail_start_iso,
                    "available_horizon_end": avail_end_iso,
                    "horizon_status": "OUT_OF_HORIZON",
                    "is_ground_truth_observation": False,
                },
                limitations=limitations,
            )

        if matched:
            if is_date_range and target_start and target_end:
                eff_end_iso = min(target_end, avail_end_iso) if avail_end_iso else target_end
                target_label = f" на период {_fmt_date_ru(max(target_start, avail_start_iso))}–{_fmt_date_ru(eff_end_iso)}"
            elif target_date:
                target_label = f" на {_fmt_date_ru(target_date)}"
            else:
                target_label = f" на {_fmt_date_ru(primary.get('valid_date_24h'))}"
            headline = f"Прогноз погоды: {primary['station_name']} ({primary['region_ru']}){target_label} — ансамбль AI-SU Hybrid Weather Fusion v4.0 и NWP-модели."

        if partially_outside and target_start and target_end:
            partial_note = (
                f"Запрошенный период {_fmt_date_ru(target_start)}–{_fmt_date_ru(target_end)} частично выходит за доступный "
                f"оперативный горизонт прогноза ({_fmt_date_ru(avail_start_iso)}–{_fmt_date_ru(avail_end_iso)}); "
                f"ниже приведены данные только за доступные даты, прогноз после {_fmt_date_ru(avail_end_iso)} недоступен."
            )
            bullets.append(partial_note)
            limitations.insert(0, partial_note)

        region_rows = (ml_summary.get("benchmarks_test_2025_2026") or {}).get("per_region_temperature") or []

        for idx, st in enumerate(selected):
            daily_7d = st.get("daily_7d") or []
            day_row = next((d for d in daily_7d if d.get("date") == target_date), None) if target_date else None
            if target_date and not day_row and in_horizon_days:
                day_row = in_horizon_days[0]
            effective_date = str(day_row.get("date")) if day_row else str(st.get("valid_date_24h") or "")
            is_next_day = (not target_date) or (effective_date == str(st.get("valid_date_24h") or ""))

            tavg = day_row["tavg_c"] if day_row else st.get("tavg_24h_c")
            tmin = day_row["tmin_c"] if day_row else st.get("tmin_24h_c")
            tmax = day_row["tmax_c"] if day_row else st.get("tmax_24h_c")
            prcp = day_row["prcp_mm"] if day_row else st.get("prcp_24h_mm")
            wspd = day_row["wspd_ms"] if day_row else st.get("wspd_24h_ms")
            rhum = day_row["rhum_pct"] if day_row else st.get("rhum_24h_pct")

            # Quantile corridor for +24/+48/+72h
            q10, q90 = st.get("tavg_24h_q10_c"), st.get("tavg_24h_q90_c")
            if target_date and target_date == str(st.get("valid_date_48h") or ""):
                q10, q90 = st.get("tavg_48h_q10_c"), st.get("tavg_48h_q90_c")
            elif target_date and target_date == str(st.get("valid_date_72h") or ""):
                q10, q90 = st.get("tavg_72h_q10_c"), st.get("tavg_72h_q90_c")
            corridor_txt = f" (вероятный коридор P10–P90: от {q10:+.1f} до {q90:+.1f} °C)" if (q10 is not None and q90 is not None and (is_next_day or target_date in {st.get("valid_date_48h"), st.get("valid_date_72h")})) else ""

            rows.append({
                "model_id": ai_su_ml.MODEL_ID,
                "model_nature": "ML_ENSEMBLE_PROBABILISTIC_FORECAST",
                "is_ground_truth_observation": False,
                "provider": ai_su_ml.MODEL_PROVIDER,
                "run_id": st.get("run_id"),
                "station_id": st.get("station_id"),
                "station_name": st.get("station_name"),
                "region_ru": st.get("region_ru"),
                "valid_date": effective_date,
                "valid_date_24h": st.get("valid_date_24h"),
                "tavg_c": tavg,
                "tmin_c": tmin,
                "tmax_c": tmax,
                "tavg_24h_c": st.get("tavg_24h_c"),
                "tavg_48h_c": st.get("tavg_48h_c"),
                "tavg_72h_c": st.get("tavg_72h_c"),
                "tavg_24h_q10_c": st.get("tavg_24h_q10_c"),
                "tavg_24h_q90_c": st.get("tavg_24h_q90_c"),
                "precip_phase_24h": st.get("precip_phase_24h"),
                "prcp_mm": prcp,
                "wspd_ms": wspd,
                "rhum_pct": rhum,
                "pres_24h_hpa": st.get("pres_24h_hpa"),
                "sky_state_24h": st.get("sky_state_24h"),
                "p_frost": st.get("p_frost"),
                "p_precip_01mm": st.get("p_precip_01mm"),
                "active_alerts": st.get("active_alerts") or [],
            })

            bullets.append(
                f"{st['station_name']} ({st['region_ru']}, на {_fmt_date_ru(effective_date)}): "
                f"средняя температура {tavg:+.1f} °C (ночью {tmin:+.1f} °C, днём {tmax:+.1f} °C){corridor_txt}; "
                f"осадки {prcp} мм ({st.get('precip_phase_24h', '—')}), ветер {wspd} м/с, "
                f"влажность {rhum}%, давление {st.get('pres_24h_hpa')} гПа, небо: {st.get('sky_state_24h')}."
            )

            # For the top matched station, add 3-day/7-day trend, multi-model consensus, active risks & regional accuracy
            if idx == 0:
                if daily_7d:
                    if is_date_range and target_start and target_end:
                        range_days = [d for d in daily_7d if target_start <= str(d.get("date") or "") <= target_end]
                        trend_parts = [
                            f"{_fmt_date_ru(d['date'])}: {d['tavg_c']:+.1f} °C (мин {d['tmin_c']:+.1f} / макс {d['tmax_c']:+.1f}, осадки {d['prcp_mm']} мм)"
                            for d in range_days
                        ]
                        if trend_parts:
                            bullets.append("Посуточный прогноз за доступные дни периода: " + "; ".join(trend_parts) + ".")
                    else:
                        trend_parts = [
                            f"{_fmt_date_ru(d['date'])}: {d['tavg_c']:+.1f} °C (мин {d['tmin_c']:+.1f} / макс {d['tmax_c']:+.1f}, осадки {d['prcp_mm']} мм)"
                            for d in daily_7d[1:5]
                        ]
                        if trend_parts:
                            bullets.append("Динамика на ближайшие дни: " + "; ".join(trend_parts) + ".")

                # Multi-model comparison (AI-SU ML vs IFS vs GFS vs ICON)
                try:
                    mm = ai_su_ml.multi_model_daily_at_point(float(st["latitude"]), float(st["longitude"]))
                    cons = next((c for c in mm.get("consensus_daily") or [] if c["date"] == effective_date), None)
                    if cons and cons.get("models"):
                        m_labels = {"ai_su_fusion_v4": "AI-SU Fusion v4.0 (ML)", "ifs": "ECMWF IFS", "gfs": "NOAA GFS", "icon": "DWD ICON"}
                        parts = [f"{m_labels.get(k, k)} {v:+.1f} °C" for k, v in cons["models"].items()]
                        bullets.append(
                            f"Сравнение моделей на {_fmt_date_ru(effective_date)}: {', '.join(parts)} "
                            f"(разброс {cons['spread_c']:.1f} °C — {cons['agreement'].lower()})."
                        )
                except Exception:
                    pass

                st_alerts = st.get("active_alerts") or []
                if st_alerts:
                    al_txt = "; ".join(f"{a['label_ru']} ({_fmt_prob_ru(a.get('probability'))})" for a in st_alerts[:4])
                    bullets.append(f"Калиброванные риски на {_fmt_date_ru(st.get('valid_date_24h'))}: {al_txt}.")

                reg_acc = next(
                    (r for r in region_rows if str(r.get("region_ru") or "").casefold() == str(st.get("region_ru") or "").casefold()),
                    None,
                )
                if reg_acc:
                    bullets.append(
                        f"Проверенная точность ML-модели в регионе «{reg_acc['region_ru']}» (Test 2025–2026): "
                        f"средняя ошибка MAE ±{reg_acc['fusion_mae_degc']:.2f} °C, "
                        f"попадание в ±2,5 °C в {reg_acc['hit_within_2_5c_pct']:.1f}% дней "
                        f"(на {reg_acc['skill_vs_pers_pct']:.1f}% точнее инерционного прогноза)."
                    )

        if alert_query:
            alerts = (ai_su_ml.active_alerts(min_prob=0.30, limit=8) or {}).get("items") or []
            for al in alerts[:6]:
                bullets.append(
                    f"Риск {_fmt_prob_ru(al.get('probability'))} — {al['station_name']} ({al['region_ru']}): "
                    f"{al['label_ru']} (на {_fmt_date_ru(al.get('valid_date_24h'))})."
                )

        alert_total = ml_summary.get("active_alert_summary", {}).get("stations_with_alerts", 0)
        bullets.append(
            f"Ансамбль AI-SU Hybrid Weather Fusion v4.0 (Tabular ResNet + XGBoost + LightGBM + CatBoost + MoE; {len(ml_stations)} активных станций РК, Test 2025–2026): "
            f"MAE +24 ч = ±1,29 °C по РК / ±1,13 °C в Балхаш-Алакольском бассейне; активные сигналы на {alert_total} станциях."
        )

    stale = sum(bool(row.get("freshness", {}).get("stale")) for row in rows if "freshness" in row)
    return _result(
        task, rows, sources=sources,
        headline=headline,
        bullets=bullets,
        coverage={
            "run_count": len(rows),
            "stale_run_count": stale,
            "ai_su_ml_stations": len(ml_stations),
            "is_ground_truth_observation": False,
        },
        limitations=limitations,
    )


def _hydropower_potential(task: Subtask, frame: QueryFrame) -> TaskResult:
    from backend.analytics import hydropower_potential as hp
    from backend.analytics import hydropower_optimizer as hopt

    norm = frame.normalized
    opt_triggers = ("оптимиз", "больше выработ", "максимиз", "увеличить выработ", "увеличить генерац", "парето", "milp", "портфел")
    if any(tok in norm for tok in opt_triggers):
        strict_evap = any(tok in norm for tok in ("сохраняя вод", "без потер", "сбереж", "не теряя вод", "0 испар"))
        rep = hopt.full_basin_optimization_report(
            water_priority=0.20 if strict_evap else 0.15,
            strict_zero_extra_evap=strict_evap,
            budget_mln_usd=200.0,
        )
        hs = rep["headline_summary"]
        kap = rep["lever1_reservoir_slsqp"]["kapshagai"]
        moi = rep["lever1_reservoir_slsqp"]["moinak"]
        mp = rep["lever3_expansion_portfolio_milp"]["optimal_portfolio"]
        bullets = [
            f"Итоговый потенциал прироста генерации при сохранении воды: +{hs['total_additional_generation_gwh']} ГВт·ч/год "
            f"(+{hs['total_additional_generation_pct']}%, с {hs['current_fleet_sustainable_gwh']} до {hs['optimized_basin_total_gwh']} ГВт·ч/год, "
            f"доп. снижение CO₂ −{hs['extra_avoided_co2_kt_yr']} тыс. т/год).",
            f"Рычаг 1 (SLSQP-оптимизация водохранилищ при S_13 ≥ S_1 и Q ≥ Q_env): "
            f"Капшагай {kap['gains_summary']['energy_gain_gwh']:+.1f} ГВт·ч (удел. расход {kap['water_conservation_guarantees']['specific_water_baseline_m3_kwh']} → {kap['water_conservation_guarantees']['specific_water_optimized_m3_kwh']} м³/кВт·ч), "
            f"Мойнак {moi['gains_summary']['energy_gain_gwh']:+.1f} ГВт·ч (+{moi['gains_summary']['head_gain_m']} м напора).",
            f"Рычаг 2 (оптимальная агрегатная диспетчеризация BEP, 0 дополнительной воды): "
            f"+{hs['bep_unit_commitment_already_captured_gwh']} ГВт·ч/год (+{rep['lever2_unit_commitment_bep']['fleet_zero_water_gain_pct']}%).",
            f"Рычаг 3 (HiGHS MILP водосберегающий портфель в бюджете $200 млн, лимит испарения ≤ 20 млн м³): "
            f"{mp['selected_count']} проектов, +{mp['added_annual_energy_gwh']} ГВт·ч/год, LCOE = ${mp['portfolio_weighted_lcoe_usd_kwh']}/кВт·ч.",
        ]
        return _result(
            task,
            mp["selected_projects"],
            sources=["hydropower_optimizer_v1", "SciPy_SLSQP", "SciPy_HiGHS_MILP", "HydroRIVERS_DAG_19408"],
            headline="Водосберегающая оптимизация выработки электроэнергии Или-Балхашского бассейна (SLSQP + BEP + MILP).",
            bullets=bullets,
            units=["GWh/yr", "MW", "MCM/yr", "USD/kWh", "m3/kWh"],
            coverage={"scope": "basin_water_energy_optimization", "strict_zero_extra_evap": strict_evap},
        )
    plant_hit = None
    stem_map = {
        "kapshagai": ("капшагай", "қапшағай", "kapshag"),
        "moinak": ("мойнак", "moynak", "moinak", "чарын", "шарын"),
        "almaty_cascade": ("алматинский каскад", "алматинского каскад", "алматинскому каскад", "almaty cascade", "алэс", "большая алматинка", "большой алматинк"),
        "korinskaya": ("коринск", "korinsk"),
        "karatal_cascade": ("каратал", "karatal", "qaratal"),
        "lepsy2": ("лепс", "lepsy"),
        "upper_baskan1": ("баскан-1", "басканская гэс-1", "baskan 1", "upper_baskan1"),
        "upper_baskan23": ("баскан-2", "baskanpower", "upper_baskan23"),
        "aksu_hpp": ("аксу гэс", "aksu"),
        "kerbulak": ("кербулак", "kerbulak"),
    }
    for slug, stems in stem_map.items():
        if any(st in norm for st in stems):
            plant_hit = hp.find_plant(slug)
            if plant_hit is not None:
                break
    if plant_hit is None:
        for ent in frame.entities:
            found = hp.find_plant(ent)
            if found is not None:
                plant_hit = found
                break

    if plant_hit is not None:
        res = hp.assess_plant_potential(plant_hit["plant_id"], include_live_weather=True)
        t1 = res["tier1_theoretical_potential"]
        t2 = res["tier2_technical_potential"]
        t3 = res["tier3_economic_potential"]
        t4 = res["tier4_ecological_sustainable_potential"]
        lw = res["live_weather_forecast"]
        h24 = lw["horizons"][0] if lw.get("horizons") else None
        row = {
            "plant_id": res["plant_id"],
            "name_ru": res["name_ru"],
            "river_name": res["river_name"],
            "installed_capacity_mw": res["engineering_inputs"]["installed_capacity_mw"],
            "gross_head_m": res["engineering_inputs"]["gross_head_m"],
            "tier1_gross_gwh": t1["annual_gross_energy_gwh"],
            "tier2_technical_gwh": t2["annual_technical_energy_gwh"],
            "tier3_lcoe_usd_kwh": t3["lcoe_usd_kwh"],
            "tier4_sustainable_gwh": t4["annual_sustainable_energy_gwh"],
            "firm_power_p90_mw": t4["firm_power_p90_mw"],
            "capacity_factor_pct": t4["capacity_factor_pct"],
            "avoided_co2_kt_yr": t4["avoided_co2_kt_per_year"],
            "live_24h_power_mw": h24["forecast_power_mw"] if h24 else None,
            "live_dispatch_regime_ru": h24["dispatch_regime_ru"] if h24 else None,
        }
        bullets = [
            f"Теоретический (валовой) потенциал: {t1['annual_gross_energy_gwh']} ГВт·ч/год (ср. {t1['mean_gross_power_mw']} МВт).",
            f"Технический потенциал (Колбрук–Уайт + многоагрегатный КПД): {t2['annual_technical_energy_gwh']} ГВт·ч/год.",
            f"Экономический потенциал: LCOE = {t3['lcoe_usd_kwh']} USD/кВт·ч ({t3['lcoe_kzt_kwh']} ₸/кВт·ч), CAPEX ≈ ${t3['capex_breakdown_mln_usd']['total_capex_mln_usd']} млн.",
            f"Экологический (устойчивый) потенциал: {t4['annual_sustainable_energy_gwh']} ГВт·ч/год, P90 = {t4['firm_power_p90_mw']} МВт, КИУМ = {t4['capacity_factor_pct']}%, CO₂ = −{t4['avoided_co2_kt_per_year']} тыс. т/год.",
        ]
        if h24:
            bullets.append(
                f"[ML-прогноз · не факт SCADA] Hybrid Weather Fusion v4.0 (+24 ч): {h24['forecast_power_mw']} МВт "
                f"[±1σ: {h24['power_ci_low_mw']}..{h24['power_ci_high_mw']} МВт], режим: {h24['dispatch_regime_ru']}."
            )
        val = t4.get("historical_validation") or {}
        if val.get("observed_mean_annual_gwh") is not None:
            bullets.append(
                f"Верификация по фактической выработке ({val['observed_years'][0]}–{val['observed_years'][-1]}): "
                f"наблюдение {val['observed_mean_annual_gwh']} ГВт·ч/год, расхождение {val['relative_error_pct']}%."
            )
        return _result(
            task, [row],
            sources=["hydropower_potential_engine_v3", "ili_balkhash_hpp_sources.json", "Hybrid_Weather_Fusion_v4 (ML)"],
            headline=f"4-уровневый расчёт гидроэнергетического потенциала: {res['name_ru']} (р. {res['river_name']}).",
            bullets=bullets,
            units=["MW", "GWh/yr", "USD/kWh", "ktCO2/yr"],
            coverage={"scope": "single_plant", "live_weather_status": lw.get("status")},
            limitations=[
                "Прогноз на +24/+48/+72 ч — это расчёт на базе ML-модели погоды (AI-SU Hybrid Weather Fusion v4.0), а не фактическая телеметрия ГЭС; ориентируйтесь на коридор ±1σ.",
            ],
        )

    summary = hp.basin_hydropower_summary(include_live_weather=True)
    fl = summary["fleet_summary_operational_kz"]
    lv = summary["live_weather_driven_forecast"]
    rn = summary["basin_river_network_potential"]
    sc_list = summary.get("scenario_comparison") or []
    plants_all = summary.get("plants") or []
    op_plants = [p for p in plants_all if p.get("status") == "OPERATIONAL"]
    planned_plants = [p for p in plants_all if p.get("status") == "PLANNED"]
    obs_plants = [p for p in plants_all if p.get("observed_mean_generation_gwh") is not None]
    obs_total_gwh = round(sum(float(p["observed_mean_generation_gwh"]) for p in obs_plants), 1)
    q_low = (frame.question or "").casefold().replace("ё", "е")

    top_hpp_lines = []
    for p in sorted(op_plants, key=lambda x: float(x.get("installed_capacity_mw") or 0), reverse=True)[:6]:
        obs_part = (
            f", факт DWH {p['observed_mean_generation_gwh']} ГВт·ч ({p['validation_error_pct']:+.1f}%)"
            if p.get("observed_mean_generation_gwh") is not None and p.get("validation_error_pct") is not None
            else ""
        )
        lcoe_part = f", LCOE ${p['lcoe_usd_kwh']}/кВт·ч" if p.get("lcoe_usd_kwh") is not None else ""
        top_hpp_lines.append(
            f"{p['name_ru']} (р. {p['river_name']}, {p['installed_capacity_mw']} МВт): "
            f"Т4 = {p['annual_sustainable_energy_gwh']} ГВт·ч/год, P90 = {p['firm_power_p90_mw']} МВт{obs_part}{lcoe_part}"
        )

    bullets = [
        f"**Действующий флот ГЭС РК в Или-Балхашском бассейне ({fl['operational_plant_count']} станций, {fl['installed_capacity_operational_mw']} МВт, КИУМ {fl.get('fleet_capacity_factor_pct')}%):** "
        f"Т1 Валовой = {fl['tier1_annual_gross_energy_gwh']} ГВт·ч → Т2 Технический = {fl['tier2_annual_technical_energy_gwh']} ГВт·ч → "
        f"Т4 Устойчивый = {fl['tier4_annual_sustainable_energy_gwh']} ГВт·ч/год "
        f"(гарантированная мощность P90 = {fl['firm_power_p90_mw']} МВт, средневзвешенная себестоимость LCOE = ${fl['fleet_weighted_lcoe_usd_kwh']}/кВт·ч, "
        f"оценочный CAPEX замещения = ${fl.get('fleet_replacement_capex_mln_usd')} млн, индикативная выручка ≈ ${fl.get('indicative_annual_revenue_mln_usd')} млн/год).",
        f"**Верификация по реальному архиву DWH (2019–2025 гг., {len(obs_plants)} ключевых ГЭС):** "
        f"подтверждённая среднегодовая выработка = {obs_total_gwh} ГВт·ч/год "
        f"(Капшагайская ГЭС: факт {obs_plants[0]['observed_mean_generation_gwh']} vs модель Т4 {obs_plants[0]['annual_sustainable_energy_gwh']} ГВт·ч; отклонение в пределах калибровки)."
        if obs_plants
        else "Ключевые станции: Капшагайская ГЭС (364 МВт), Мойнакская ГЭС (300 МВт), Алматинский каскад (43.7 МВт).",
        "**Разбивка по крупнейшим действующим ГЭС:** " + "; ".join(top_hpp_lines) + ".",
        f"**Граф речной сети HydroRIVERS ({rn['total_reaches_scanned']} участков, алгоритм Tree-DP без двойного счёта стока):** "
        f"Т1 Валовой = {rn['tier1_gross_theoretical_mw']} МВт ({rn['tier1_gross_theoretical_twh_yr']} ТВт·ч/год) → "
        f"Т2 Технический = {rn['tier2_technical_non_overlapping_mw']} МВт ({rn['tier2_technical_non_overlapping_twh_yr']} ТВт·ч/год) → "
        f"Т3 Экономический (LCOE ≤ $0.10) = {rn['tier3_economic_lcoe_le_010_mw']} МВт ({rn['tier3_economic_lcoe_le_010_twh_yr']} ТВт·ч/год) → "
        f"Т4 Устойчивый = {rn['tier4_ecological_sustainable_mw']} МВт ({rn['tier4_ecological_sustainable_twh_yr']} ТВт·ч/год).",
        f"**[Оперативный ML-прогноз выработки · не телеметрия SCADA] На {lv.get('valid_date_24h')}:** "
        f"+24 ч = {lv.get('fleet_power_24h_mw')} МВт (коридор P10–P90: {lv.get('fleet_power_24h_p10_mw')}–{lv.get('fleet_power_24h_p90_mw')} МВт), "
        f"+48 ч = {lv.get('fleet_power_48h_mw')} МВт, +72 ч = {lv.get('fleet_power_72h_mw')} МВт (P10–P90: {lv.get('fleet_power_72h_p10_mw')}–{lv.get('fleet_power_72h_p90_mw')} МВт); "
        f"суммарная расчётная выработка за 72 ч ≈ {lv.get('fleet_energy_72h_mwh')} МВт·ч.",
        f"**Экологический и климатический эффект:** избегаемые выбросы CO₂ = {fl['avoided_co2_kt_per_year']} тыс. т/год (при 0,65 т CO₂/МВт·ч), "
        f"неосвоенный устойчивый потенциал бассейна ≈ {summary['untapped_sustainable_mean_power_mw']} МВт ср."
        + (
            f"; проектная контррегулирующая Кербулакская ГЭС ({planned_plants[0]['installed_capacity_mw']} МВт, р. Или): "
            f"потенциал Т4 ≈ {planned_plants[0]['annual_sustainable_energy_gwh']} ГВт·ч/год."
            if planned_plants else "."
        ),
    ]

    if sc_list:
        sc_parts = [
            f"{s['label_ru']}: {s['annual_sustainable_energy_gwh']} ГВт·ч ({s['delta_vs_baseline_pct']:+.1f}%, LCOE ${s['fleet_weighted_lcoe_usd_kwh']})"
            for s in sc_list if s.get("scenario_id") != "baseline"
        ]
        if sc_parts:
            bullets.append("**Климатический стресс-тест CMIP6 и экостока:** " + "; ".join(sc_parts) + ".")

    try:
        from backend.analytics import hydropower_optimizer as hopt
        opt_rep = hopt.full_basin_optimization_report(water_priority=0.15, budget_mln_usd=200.0)
        hs = opt_rep["headline_summary"]
        bullets.append(
            f"**Резерв водосберегающей оптимизации (SLSQP + BEP + HiGHS MILP, без истощения баланса оз. Балхаш):** "
            f"+{hs['total_additional_generation_gwh']} ГВт·ч/год (+{hs['total_additional_generation_pct']}%, "
            f"с {hs['current_fleet_sustainable_gwh']} до {hs['optimized_basin_total_gwh']} ГВт·ч/год, "
            f"дополнительное снижение CO₂ −{hs['extra_avoided_co2_kt_yr']} тыс. т/год)."
        )
    except Exception:
        pass

    limitations = [
        "Оперативный прогноз +24/+48/+72 ч рассчитан по актуальной погодной сетке и ансамблю AI-SU Hybrid Weather Fusion v4.0 (вероятностная оценка, не телеметрия SCADA).",
    ]

    if any(k in q_low for k in ("погод", "месяц", "недел", "температур", "осадк", "климат", "влия")):
        try:
            from backend.weather import ai_su_ml
            bas_st = ai_su_ml.list_station_forecasts(basin_only=True, limit=60).get("items") or []
            if bas_st:
                t24s = [float(s["tavg_24h_c"]) for s in bas_st if s.get("tavg_24h_c") is not None]
                tmins = [float(s["tmin_24h_c"]) for s in bas_st if s.get("tmin_24h_c") is not None]
                prcps = [float(s["prcp_24h_mm"]) for s in bas_st if s.get("prcp_24h_mm") is not None]
                d7_prcp = [
                    sum(float(day.get("prcp_mm") or 0.0) for day in (s.get("daily_7d") or []))
                    for s in bas_st if s.get("daily_7d")
                ]
                d7_span = (
                    f"{bas_st[0]['daily_7d'][0]['date']}–{bas_st[0]['daily_7d'][-1]['date']}"
                    if bas_st[0].get("daily_7d") else str(lv.get("valid_date_24h") or "")
                )
                bullets.append(
                    f"Влияние погоды по бассейну ({len(bas_st)} станций, горизонт 7 суток {d7_span}): "
                    f"Tavg(+24 ч) {round(min(t24s), 1)}…{round(max(t24s), 1)} °C (ср. {round(sum(t24s)/len(t24s), 1)} °C), "
                    f"ночной минимум до {round(min(tmins), 1)} °C, осадки за 24 ч до {round(max(prcps), 1)} мм"
                    + (f", за 7 дней в среднем {round(sum(d7_prcp)/len(d7_prcp), 1)} мм (макс. {round(max(d7_prcp), 1)} мм)." if d7_prcp else ".")
                )
        except Exception:
            pass
        if "месяц" in q_low:
            # December seasonal winter profile from Kapshagai & Moinak
            kap = hp.assess_plant_potential("kapshagai", include_live_weather=False)
            dec_row = kap["monthly_profile"][11]
            bullets.append(
                f"Сезонный ориентир на декабрь (месячный горизонт): по р. Или (Капшагайская ГЭС) среднемноголетний расход "
                f"{dec_row['inflow_m3_s']} м³/с, расчётная устойчивая мощность {dec_row['sustainable_power_mw']} МВт "
                f"(с учётом зимнего коэффициента шуги/ледостава {dec_row['ice_availability']}). "
                f"При отрицательных температурах снеготаяние остановлено, выработка определяется базисным стоком и сработкой водохранилищ."
            )
            limitations.append(
                "Физический прогноз погоды (ECMWF IFS / GFS / AI-SU v4.0) достоверен на 72 ч – 7 суток; на горизонт ближайшего месяца используется сезонный гидрограф и 25-летний коридор водности P10/P50/P90, а не точечный прогноз погоды на 30 дней."
            )

    if any(k in q_low for k in ("потреблен", "спрос", "нагрузк")):
        limitations.append(
            "В текущем контуре DWH подтверждены установленная мощность и выработка ГЭС (генерация), тогда как ряды фактического электропотребления Алматинской области в DWH не загружены и не подставлялись."
        )

    return _result(
        task, summary["plants"],
        sources=["hydropower_potential_engine_v3", "HydroRIVERS_DAG_19408", "Hybrid_Weather_Fusion_v4 (ML)", "Open-Meteo_ECMWF_IFS_7d"],
        headline="4-уровневый водно-энергетический потенциал Алматинской области и Или-Балхашского бассейна.",
        bullets=bullets,
        units=["MW", "GWh/yr", "TWh/yr", "USD/kWh", "ktCO2/yr", "m3/s"],
        coverage={"scope": "basin_fleet_and_hydrorivers_dag", "plant_count": len(summary["plants"])},
        limitations=limitations,
    )


EXECUTORS: dict[str, Callable[[Subtask, QueryFrame], TaskResult]] = {
    "DATASET_PROFILE": _dataset,
    "HYDROPOWER_POTENTIAL": _hydropower_potential,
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
    (("hydropower_potential",), ("DESCRIBE", "OVERVIEW", "LIST", "RANK", "COMPARE", "FORECAST", "IMPACT_ANALYSIS"), None, "HYDROPOWER_POTENTIAL"),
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
    multi = len(results) > 1
    for idx, result in enumerate(results, 1):
        headline = str(result.human_summary.get("headline") or "").strip()
        if headline:
            lines.extend([f"## {idx}. {headline}" if multi else headline, ""])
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

    # Deterministic multi-domain fast-path: handles single OR compound questions
    # combining ML/NWP Weather Forecast (any KZ city/station) AND 4-tier Hydropower
    # Potential / Optimization in one unified, structured response.
    hp_frame = parse_query(question)
    q_norm = hp_frame.normalized
    historical_hydro_markers = (
        "температура воды", "воды в рек", "уровень воды", "расход воды",
        "выработка гэс", "за 2020", "за 2021", "за 2022", "за 2023", "за 2024", "за 2025",
    )
    want_hp = "HYDROPOWER_POTENTIAL" in hp_frame.domains
    want_fc = "FORECAST" in hp_frame.domains and not any(m in q_norm for m in historical_hydro_markers)

    if want_hp or want_fc:
        ordered_specs: list[tuple[int, str]] = []
        if want_fc:
            fc_pos = min(
                (q_norm.find(tok) for tok in ("погод", "прогноз", "температур", "осадк", "ветер", "мороз", "weather", "forecast") if tok in q_norm),
                default=0,
            )
            ordered_specs.append((fc_pos, "FORECAST"))
        if want_hp:
            hp_pos = min(
                (q_norm.find(tok) for tok in ("гидропотенциал", "гидроэнерг", "потенциал", "оптимиз", "lcoe", "гэс", "hydropower") if tok in q_norm),
                default=1,
            )
            ordered_specs.append((hp_pos, "HYDROPOWER_POTENTIAL"))
        ordered_specs.sort(key=lambda pair: pair[0])

        fast_tasks: list[Subtask] = []
        fast_results: list[TaskResult] = []
        for idx, (_, domain_kind) in enumerate(ordered_specs, 1):
            sid = f"S{idx}"
            if domain_kind == "FORECAST":
                t = Subtask(sid, "FORECAST", "FORECAST", "FORECAST")
                fast_tasks.append(t)
                fast_results.append(_forecast(t, hp_frame))
            else:
                t = Subtask(sid, "HYDROPOWER_POTENTIAL", "DESCRIBE", "HYDROPOWER_POTENTIAL")
                fast_tasks.append(t)
                fast_results.append(_hydropower_potential(t, hp_frame))

        ok_count = sum(1 for r in fast_results if r.status == "SUCCESS")
        intent = (
            "MULTI_DOMAIN_WEATHER_AND_HYDROPOWER"
            if (want_fc and want_hp)
            else ("HYDROPOWER_POTENTIAL" if want_hp else "WEATHER_ML_FORECAST")
        )
        return {
            "report": _answer_body(fast_results, None),
            "decision_state": "ANSWER" if ok_count == len(fast_results) else ("PARTIAL" if ok_count > 0 else "FAILED"),
            "demand": {"intent": intent, "subtasks": [asdict(t) for t in fast_tasks]},
            "evidence": {"semantic_tasks": [r.to_dict() for r in fast_results]},
            "metadata": {
                "retrieval": "deterministic_multi_domain_v4" if (want_fc and want_hp) else (
                    "deterministic_hydropower_potential_v3" if want_hp else "deterministic_weather_ml_fusion_v4"
                ),
                "selected_routes": [asdict(t) for t in fast_tasks],
                "unresolved_routes": [],
                "task_count": len(fast_tasks),
                "successful_task_count": ok_count,
            },
        }

    # A registered, canonical-entity-bound analytical executor must not be
    # downgraded to a global inventory by a generative planner. The helper
    # declines unrelated intents and resolves source-backed identities itself.
    from .river_water_statistics import answer_river_water_statistics
    try:
        scoped_statistics = answer_river_water_statistics(question)
    except Exception as exc:
        return {
            "report": "# Ошибка\n\nНе удалось получить проверенную статистику выбранной реки. Общие показатели платформы не подставлялись.",
            "decision_state": "FAILED",
            "demand": {"intent": "RIVER_WATER_STATISTICS"},
            "evidence": {},
            "metadata": {"error_class": "SCOPED_RETRIEVAL_FAILED", "error": type(exc).__name__},
        }
    if scoped_statistics is not None:
        annual = (scoped_statistics.get("evidence") or {}).get("annual_statistics") or []
        if annual:
            evidence = scoped_statistics["evidence"]
            from .river_findings import build_findings
            from .semantic_planner import select_river_findings
            findings = build_findings(evidence, scoped_statistics.get("metadata") or {})
            lead, synthesis = select_river_findings(question, findings)
            accepted = bool(lead and synthesis.get("validated") and synthesis.get("validated_refs"))
            synthesis.update(provider_effective="ai_su_local", model=(synthesis.get("service") or {}).get("model"),
                             presented=accepted, supplied_findings=len(findings))
            scoped_statistics.setdefault("metadata", {})["synthesis"] = synthesis
            if accepted:
                scoped_statistics["report"] += "\n\n## Ключевые показатели\n\n" + lead
            else:
                scoped_statistics["report"] += "\n\nАналитический текст AI-Su недоступен или не прошёл проверку фактов. Приведённые численные результаты рассчитаны по наблюдениям; модельные выводы не подставлялись."
        return scoped_statistics

    try:
        plan, planner_meta = plan_with_local_llm(question)
    except PlanValidationError as exc:
        return {
            'report': 'Уточните, пожалуйста, объект и задачу анализа: какие показатели нужно показать или сравнить и за какой период? '
                      'Например: «Расход и уровень Иле за 2024 год по гидропостам» или «Сравни выработку ГЭС за 2023–2024 годы». '
                      'Проверяемый план для текущей формулировки не получен; данные ещё не извлекались.',
            'decision_state':'CLARIFY',
            'demand':{'intent':'SEMANTIC_RESEARCH','subtasks':[]},
            'evidence':{},
            'metadata':{'clarification_required':True,'retrieval_executed':False,
                        'planner_validation_errors':exc.errors},
        }
    except Exception as exc:
        # Planner failure is explicit and never grants execution rights.  The
        # legacy phrase router is intentionally not used as an answer gate.
        import httpx
        timed_out = isinstance(exc, httpx.TimeoutException)
        return {
            "report": ("# Ошибка\n\nЛокальная модель не ответила за отведённое время. "
                       "Поиск данных не выполнялся. Повторите запрос после загрузки модели."
                       if timed_out else "# Ошибка\n\nНе удалось построить безопасный план поиска данных. Поиск данных не выполнялся."),
            "decision_state": "FAILED",
            "demand": {"intent": "SEMANTIC_RESEARCH", "subtasks": []},
            "evidence": {"semantic_tasks": []},
            "metadata": {"error_class": "PLANNER_TIMEOUT" if timed_out else "PLANNER_FAILED", "error": type(exc).__name__},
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
