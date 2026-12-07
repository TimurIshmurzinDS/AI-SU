
from __future__ import annotations

import os
import re
import json
from datetime import date
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

# V22.4 PARSER GRAPHDB SOURCE OF TRUTH
PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROJECT_ENV = PROJECT_ROOT / ".env"

# Parser DWH/GraphDB are the source of truth.
# override=True prevents stale shell variables from forcing port 7200.
load_dotenv(PROJECT_ENV, override=False)

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine


GRAPH_SEMANTIC = os.getenv("GRAPHDB_SEMANTIC_GRAPH", "https://aiforenergy.kz/graph/semantic")
GRAPH_PROVENANCE = os.getenv("GRAPHDB_PROVENANCE_GRAPH", "https://aiforenergy.kz/graph/provenance")

TABLE_LABELS = {
    "eo_scene": "Каталог спутниковых сцен",
    "eo_processing_run": "Запуски обработки спутниковых данных",
    "eo_source_asset": "Исходные растровые ресурсы спутниковых сцен",
    "eo_derived_artifact": "Производные геопространственные артефакты",
    "fact_eo_observation": "Спутниковые показатели воды",
    "vw_eo_water_observations": "Спутниковые наблюдения воды",
    "vw_eo_water_observations_audit": "Спутниковые наблюдения воды — история и аудит",
    "bridge_energy_relation": "Связи энергетических объектов",
    "bridge_hpp_hydrology_station": "Evidence-backed HPP to hydrological station links",
    "bridge_entity_alias": "Альтернативные названия сущностей",
    "bridge_hydro_scope_entity": "Сущности гидрологического охвата",
    "dim_document": "Документы",
    "dim_energy_facility": "Энергетические объекты",
    "dim_energy_unit": "Энергоблоки и установки",
    "dim_entity": "Канонические сущности",
    "dim_hydro_registry_contact": "Контакты реестра ГЭС",
    "dim_parameter": "Параметры наблюдений",
    "dim_region": "Регионы",
    "dim_source": "Источники данных",
    "dwh_load_log": "Журнал загрузок DWH",
    "fact_hydropower_generation_quarterly": "Квартальная выработка ГЭС",
    "fact_hydropower_tariff": "Тарифы ГЭС",
    "fact_hydropower_workforce": "Рабочая сила ГЭС",
    "fact_observation": "Наблюдения",
    "fact_provenance": "Происхождение данных",
    "vw_energy_map_points": "Карта энергетических объектов",
    "vw_hydro_registry_directory": "Справочник реестра ГЭС",
    "vw_hydro_scope_entities": "Сущности бассейна",
    "vw_hydro_scope_observations": "Наблюдения бассейна",
    "vw_hydropower_generation_registry": "Выработка ГЭС — сводный вид",
    "vw_hydropower_tariff_registry": "Тарифы ГЭС — сводный вид",
    "vw_hydropower_topology": "Гидрологическая топология",
    "vw_hydropower_workforce_registry": "Рабочая сила ГЭС — сводный вид",
    "vw_hpp_hydrology_closure": "HPP hydrology evidence closure",
    "vw_hpp_hydrology_daily": "HPP-linked daily hydrology observations",
    "vw_hpp_hydrology_monthly": "HPP-linked monthly hydrology aggregates",
    "vw_hpp_hydrology_quarterly": "HPP hydrology and generation by exact quarter",
    "vw_hpp_hydrology_quarterly_features": "Resolution-safe quarterly lag features",
    "vw_hpp_hydrology_quarterly_association": "Non-causal quarterly associations",
    "dim_weather_ml_station": "Метеостанции РК — AI-SU Weather ML (139 ст.)",
    "fact_weather_ml_daily_observation": "Очищенные суточные метеонаблюдения РК (2000–2026)",
    "fact_weather_ml_forecast_daily": "Прогнозы AI-SU Hybrid Weather Fusion v4.0 (24 параметра)",
    "fact_weather_ml_benchmark_metric": "Метрики верификации AI-SU Weather ML (Test 2025–2026)",
    "vw_latest_weather_ml_forecasts": "Актуальные прогнозы погоды AI-SU v4.0 по Казахстану",
    "vw_weather_ml_active_alerts": "Активные штормовые и погодные предупреждения AI-SU v4.0",
    "fact_hydropower_potential_assessment": "4-уровневая оценка гидроэнергетического потенциала ГЭС",
    "fact_hydropower_forecast_daily": "Оперативный метео-гидроэнергетический прогноз ГЭС (+24/+48/+72 ч)",
    "vw_latest_hydropower_potential": "Актуальный гидроэнергетический потенциал ГЭС бассейна",
    "fact_reservoir_optimization_run": "Оптимизация режимов водохранилищ (SLSQP: энергия + сохранение воды)",
    "fact_reservoir_optimization_monthly": "Помесячный оптимальный график сработки и уровней водохранилищ",
    "fact_basin_milp_portfolio": "Водосберегающий инвестиционный портфель расширения ГЭС (HiGHS MILP)",
    "fact_dwh_data_quality_audit": "Аудит качества и полноты данных DWH (DQ-мониторинг)",
    "vw_water_energy_optimization_summary": "Сводная витрина водо-энергетической оптимизации ГЭС",
    "vw_dwh_data_quality_latest": "Актуальный статус качества наборов данных DWH",
    "dim_hpp_engineering_passport": "Инженерные паспорта и характеристики турбин ГЭС РК",
    "dim_reservoir_bathymetry_curve": "Батиметрические кривые водохранилищ (уровень–объём–площадь)",
    "fact_basin_climate_hydrology_normals": "25-летние климатические нормы и водность Или-Балхаша (2000–2025)",
    "vw_hpp_full_digital_twin": "Цифровой двойник ГЭС (паспорт + 4-уровневый потенциал + оптимизация)",
}
COLUMN_LABELS = {
    "relation_id": "ID связи", "subject_entity_id": "Исходная сущность",
    "predicate": "Тип связи", "object_entity_id": "Целевая сущность",
    "relation_status": "Статус связи", "share_percent": "Доля, %",
    "metadata": "Метаданные", "created_at": "Создано", "updated_at": "Обновлено",
    "entity_id": "ID сущности", "facility_id": "ID объекта", "facility_name": "Объект",
    "name": "Название", "canonical_name": "Каноническое название", "entity_type": "Тип сущности",
    "region_id": "ID региона", "region_name": "Регион", "source_id": "ID источника",
    "source_name": "Источник", "document_id": "ID документа", "document_name": "Документ",
    "year": "Год", "quarter": "Квартал", "generation_value": "Выработка",
    "generation_mwh": "Выработка, МВт·ч", "generation_kwh": "Выработка, кВт·ч",
    "capacity_mw": "Мощность, МВт", "commissioning_year": "Год ввода",
    "hydropower_type": "Тип ГЭС", "tariff": "Тариф", "tariff_value": "Тариф",
    "tariff_unit": "Единица тарифа", "male_count": "Мужчины", "female_count": "Женщины",
    "men_count": "Мужчины", "women_count": "Женщины", "male_jobs": "Мужчины",
    "female_jobs": "Женщины", "total_jobs": "Всего работников", "workforce_total": "Всего работников",
    "latitude": "Широта", "longitude": "Долгота", "lat": "Широта", "lon": "Долгота",
    "parameter_name": "Параметр", "value": "Значение", "unit": "Единица измерения",
    "observed_at": "Время наблюдения", "email": "Email", "phone": "Телефон",
    "organization_name": "Организация", "operator_name": "Оператор", "owner_name": "Владелец",
}
NUMERIC_TYPES = ("INTEGER", "BIGINT", "SMALLINT", "NUMERIC", "DECIMAL", "FLOAT", "REAL", "DOUBLE", "MONEY")
DATE_TYPES = ("DATE", "TIME", "TIMESTAMP", "DATETIME")


def humanize(name: str) -> str:
    if name in COLUMN_LABELS:
        return COLUMN_LABELS[name]
    value = name.strip("_").replace("_", " ")
    value = re.sub(r"\bid\b", "ID", value, flags=re.I)
    value = re.sub(r"\burl\b", "URL", value, flags=re.I)
    value = re.sub(r"\bwkt\b", "WKT", value, flags=re.I)
    return value[:1].upper() + value[1:]


def table_label(name: str) -> str:
    if name in TABLE_LABELS:
        return TABLE_LABELS[name]
    value = name
    for prefix in ("fact_", "dim_", "bridge_", "vw_", "dwh_"):
        if value.startswith(prefix):
            value = value[len(prefix):]
            break
    return humanize(value)


def short_iri(value: str | None) -> str:
    if not value:
        return ""
    return re.split(r"[/#]", value.rstrip("/#"))[-1] or value


def engine() -> Engine:
    url = os.getenv("DWH_DATABASE_URL", "postgresql+psycopg://hydro:hydro@localhost:5433/hydro_dwh").strip()
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    options = {'connect_timeout': 5} if url.startswith('postgresql') else {}
    return create_engine(url, pool_pre_ping=True, future=True, connect_args=options)


def kind(type_name: str) -> str:
    upper = type_name.upper()
    if any(t in upper for t in NUMERIC_TYPES):
        return "numeric"
    if any(t in upper for t in DATE_TYPES):
        return "datetime"
    if "BOOL" in upper:
        return "boolean"
    if "JSON" in upper:
        return "json"
    return "text"


def q(engine_: Engine, name: str) -> str:
    return engine_.dialect.identifier_preparer.quote(name)


import time
import threading

_CACHE_LOCK = threading.Lock()
_CATALOG_CACHE: dict[bool, tuple[float, dict[str, Any]]] = {}
_GRAPH_SUMMARY_CACHE: tuple[float, dict[str, Any]] | None = None
_CACHE_TTL_SECONDS = 300.0


def catalog(include_counts: bool = True) -> dict[str, Any]:
    now = time.monotonic()
    with _CACHE_LOCK:
        hit = _CATALOG_CACHE.get(include_counts)
        if hit and (now - hit[0]) < _CACHE_TTL_SECONDS:
            return hit[1]
    eng = engine()
    try:
        datasets = []
        with eng.connect() as conn:
            # 1. Single fast query for all public tables & views (instead of 130 inspector calls)
            rel_rows = conn.execute(
                text(
                    """
                    SELECT table_name, table_type
                    FROM information_schema.tables
                    WHERE table_schema = 'public'
                      AND table_type IN ('BASE TABLE', 'VIEW')
                    ORDER BY table_type, table_name
                    """
                )
            ).fetchall()
            tables = sorted(r[0] for r in rel_rows if r[1] == "BASE TABLE")
            views = sorted(r[0] for r in rel_rows if r[1] == "VIEW")
            view_set = set(views)

            # 2. Single fast query for all columns across all 130 tables & views
            col_rows = conn.execute(
                text(
                    """
                    SELECT table_name, column_name, data_type, udt_name, is_nullable
                    FROM information_schema.columns
                    WHERE table_schema = 'public'
                    ORDER BY table_name, ordinal_position
                    """
                )
            ).fetchall()
            cols_by_table: dict[str, list[dict[str, Any]]] = {}
            for tname, cname, dtype, udt, is_null in col_rows:
                type_name = (dtype or udt or "text").upper()
                cols_by_table.setdefault(tname, []).append({
                    "name": cname,
                    "label": humanize(cname),
                    "type": type_name,
                    "kind": kind(type_name),
                    "nullable": is_null != "NO",
                })

            # 3. Single fast query for all foreign keys across all base tables
            fk_rows = conn.execute(
                text(
                    """
                    SELECT
                        con.conrelid::regclass::text AS src_table,
                        att.attname AS src_col,
                        con.confrelid::regclass::text AS dst_table,
                        fatt.attname AS dst_col,
                        con.conname
                    FROM pg_constraint con
                    JOIN pg_namespace nsp ON nsp.oid = con.connamespace
                    JOIN LATERAL unnest(con.conkey, con.confkey) AS cols(src_attnum, dst_attnum) ON TRUE
                    JOIN pg_attribute att ON att.attrelid = con.conrelid AND att.attnum = cols.src_attnum
                    JOIN pg_attribute fatt ON fatt.attrelid = con.confrelid AND fatt.attnum = cols.dst_attnum
                    WHERE con.contype = 'f' AND nsp.nspname = 'public'
                    ORDER BY src_table, con.conname
                    """
                )
            ).fetchall()
            fks_grouped: dict[tuple[str, str], dict[str, Any]] = {}
            for src_t, src_c, dst_t, dst_c, conname in fk_rows:
                src_clean = src_t.split(".")[-1].strip('"')
                dst_clean = dst_t.split(".")[-1].strip('"')
                key = (src_clean, conname)
                entry = fks_grouped.setdefault(
                    key,
                    {"columns": [], "referred_table": dst_clean, "referred_columns": []},
                )
                entry["columns"].append(src_c)
                entry["referred_columns"].append(dst_c)
            fks_by_table: dict[str, list[dict[str, Any]]] = {}
            for (src_clean, _), fk_obj in fks_grouped.items():
                fks_by_table.setdefault(src_clean, []).append(fk_obj)

            # 4. Fast table row counts from pg_stat_user_tables / pg_class (1 query instead of 130 COUNT(*))
            counts_by_table: dict[str, int] = {}
            if include_counts:
                stat_rows = conn.execute(
                    text(
                        """
                        SELECT c.relname,
                               GREATEST(COALESCE(s.n_live_tup, 0), COALESCE(c.reltuples::bigint, 0), 0) AS est_rows
                        FROM pg_class c
                        JOIN pg_namespace n ON n.oid = c.relnamespace
                        LEFT JOIN pg_stat_user_tables s ON s.relid = c.oid
                        WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p', 'm')
                        """
                    )
                ).fetchall()
                for rname, est in stat_rows:
                    counts_by_table[rname] = int(est or 0)

            for name in tables + views:
                is_view = name in view_set
                row_count = None
                if include_counts:
                    row_count = None if is_view else counts_by_table.get(name, 0)
                datasets.append({
                    "name": name,
                    "label": table_label(name),
                    "kind": "view" if is_view else "table",
                    "columns": cols_by_table.get(name, []),
                    "foreign_keys": [] if is_view else fks_by_table.get(name, []),
                    "row_count": row_count,
                })
        result = {
            "database": "hydro_dwh",
            "label": "Energy Data Warehouse",
            "table_count": len(tables),
            "view_count": len(views),
            "total_rows": sum((d.get("row_count") or 0) for d in datasets if d["kind"] == "table"),
            "datasets": datasets,
        }
        with _CACHE_LOCK:
            _CATALOG_CACHE[include_counts] = (time.monotonic(), result)
        return result
    finally:
        eng.dispose()


def relationships() -> dict[str, Any]:
    data = catalog(include_counts=True)
    nodes = [{
        "id": d["name"], "label": d["label"], "technical_name": d["name"],
        "kind": d["kind"], "row_count": d.get("row_count") or 0,
    } for d in data["datasets"]]
    edges = []
    seen = set()
    for d in data["datasets"]:
        for fk in d["foreign_keys"]:
            target = fk.get("referred_table")
            if target:
                pair = (d["name"], target, tuple(fk.get("columns") or []))
                if pair not in seen:
                    seen.add(pair)
                    edges.append({
                        "source": d["name"], "target": target, "label": "FK",
                        "source_columns": fk.get("columns") or [],
                        "target_columns": fk.get("referred_columns") or [],
                        "inferred": False,
                    })
    # Conservative inferred links for warehouse schemas without physical FKs.
    dimensions = [d for d in data["datasets"] if d["name"].startswith("dim_")]
    for d in data["datasets"]:
        if d["name"].startswith("dim_"):
            continue
        fields = {c["name"] for c in d["columns"]}
        for dim in dimensions:
            dim_fields = {c["name"] for c in dim["columns"]}
            shared = sorted(x for x in fields & dim_fields if x.endswith("_id"))
            if shared:
                key = (d["name"], dim["name"], tuple(shared[:2]))
                if key not in seen:
                    seen.add(key)
                    edges.append({
                        "source": d["name"], "target": dim["name"], "label": "ID",
                        "source_columns": shared[:2], "target_columns": shared[:2],
                        "inferred": True,
                    })
    return {"nodes": nodes, "edges": edges}


def dataset_rows(dataset: str, limit: int = 80, offset: int = 0) -> dict[str, Any]:
    data = catalog(include_counts=False)
    ds = next((d for d in data["datasets"] if d["name"] == dataset), None)
    if not ds:
        raise ValueError(f"Unknown dataset: {dataset}")
    eng = engine()
    try:
        with eng.connect() as conn:
            total = int(conn.execute(text(f"SELECT COUNT(*) FROM {q(eng, dataset)}")).scalar() or 0)
            rows = [dict(r._mapping) for r in conn.execute(
                text(f"SELECT * FROM {q(eng, dataset)} LIMIT :limit OFFSET :offset"),
                {"limit": max(1, min(limit, 500)), "offset": max(0, offset)},
            )]
        return {"dataset": dataset, "label": ds["label"], "columns": ds["columns"], "rows": rows, "total": total}
    finally:
        eng.dispose()


def dataset_profile(dataset: str) -> dict[str, Any]:
    rows = dataset_rows(dataset, 20, 0)
    eng = engine()
    try:
        nulls = {}
        with eng.connect() as conn:
            for col in rows["columns"][:40]:
                nulls[col["name"]] = int(conn.execute(
                    text(f"SELECT COUNT(*) FROM {q(eng, dataset)} WHERE {q(eng, col['name'])} IS NULL")
                ).scalar() or 0)
        return {**rows, "nulls": nulls}
    finally:
        eng.dispose()


def execute_query(payload: dict[str, Any]) -> dict[str, Any]:
    dataset = payload.get("dataset")
    data = catalog(include_counts=False)
    ds = next((d for d in data["datasets"] if d["name"] == dataset), None)
    if not ds:
        raise ValueError(f"Unknown dataset: {dataset}")
    valid = {c["name"]: c for c in ds["columns"]}
    dimensions = payload.get("dimensions") or []
    measures = payload.get("measures") or []
    limit = max(1, min(int(payload.get("limit") or 500), 5000))
    eng = engine()
    try:
        select_parts = []
        group_parts = []
        labels = {}
        has_agg = False
        for field in dimensions:
            if field not in valid:
                raise ValueError(f"Unknown field: {field}")
            select_parts.append(f"{q(eng, field)} AS {q(eng, field)}")
            group_parts.append(q(eng, field))
            labels[field] = valid[field]["label"]
        for i, m in enumerate(measures):
            field = m.get("field")
            agg = m.get("aggregation", "sum")
            if field not in valid:
                raise ValueError(f"Unknown field: {field}")
            qf = q(eng, field)
            if agg == "none":
                expr = qf
            elif agg == "sum":
                expr, has_agg = f"SUM({qf})", True
            elif agg == "avg":
                expr, has_agg = f"AVG({qf})", True
            elif agg == "min":
                expr, has_agg = f"MIN({qf})", True
            elif agg == "max":
                expr, has_agg = f"MAX({qf})", True
            elif agg == "count":
                expr, has_agg = f"COUNT({qf})", True
            elif agg == "count_distinct":
                expr, has_agg = f"COUNT(DISTINCT {qf})", True
            else:
                raise ValueError(f"Unsupported aggregation: {agg}")
            alias = m.get("alias") or ("value" if len(measures) == 1 else f"measure_{i+1}")
            select_parts.append(f"{expr} AS {q(eng, alias)}")
            labels[alias] = valid[field]["label"]
        if not select_parts:
            raise ValueError("Выберите хотя бы одно поле")
        sql = f"SELECT {', '.join(select_parts)} FROM {q(eng, dataset)}"
        parameters: dict[str, Any] = {"limit": limit}
        where_parts = []
        for index, item in enumerate(payload.get("filters") or []):
            field = item.get("field")
            operator = item.get("operator", "eq")
            value = item.get("value")
            if field not in valid:
                raise ValueError(f"Unknown filter field: {field}")
            column = q(eng, field)
            parameter = f"filter_{index}"
            if operator in {"eq", "neq", "gt", "gte", "lt", "lte"}:
                symbols = {"eq": "=", "neq": "<>", "gt": ">", "gte": ">=", "lt": "<", "lte": "<="}
                where_parts.append(f"{column} {symbols[operator]} :{parameter}")
                parameters[parameter] = value
            elif operator in {"contains", "starts_with"}:
                where_parts.append(f"CAST({column} AS TEXT) ILIKE :{parameter}")
                parameters[parameter] = f"%{value}%" if operator == "contains" else f"{value}%"
            elif operator in {"in", "not_in"}:
                values = value if isinstance(value, list) else [value]
                if not values:
                    where_parts.append("1 = 0" if operator == "in" else "1 = 1")
                else:
                    names = []
                    for value_index, member in enumerate(values):
                        name = f"{parameter}_{value_index}"
                        names.append(f":{name}")
                        parameters[name] = member
                    where_parts.append(
                        f"{column} {'NOT IN' if operator == 'not_in' else 'IN'} ({', '.join(names)})"
                    )
            elif operator == "between":
                if not isinstance(value, list) or len(value) != 2:
                    raise ValueError("Between filter requires two values")
                where_parts.append(f"{column} BETWEEN :{parameter}_start AND :{parameter}_end")
                parameters[f"{parameter}_start"], parameters[f"{parameter}_end"] = value
            elif operator in {"is_null", "not_null"}:
                where_parts.append(f"{column} IS {'NOT ' if operator == 'not_null' else ''}NULL")
            else:
                raise ValueError(f"Unsupported filter operator: {operator}")
        if where_parts:
            sql += " WHERE " + " AND ".join(where_parts)
        if has_agg and group_parts:
            sql += " GROUP BY " + ", ".join(group_parts)
        order_parts = []
        for item in payload.get("order_by") or []:
            field = item.get("field")
            direction = str(item.get("direction", "asc")).lower()
            if field not in valid and field not in labels:
                raise ValueError(f"Unknown order field: {field}")
            if direction not in {"asc", "desc"}:
                raise ValueError("Unsupported order direction")
            order_parts.append(f"{q(eng, field)} {direction.upper()}")
        if order_parts:
            sql += " ORDER BY " + ", ".join(order_parts)
        sql += " LIMIT :limit"
        with eng.connect() as conn:
            result = conn.execute(text(sql), parameters)
            rows = [dict(r._mapping) for r in result]
        columns = list(rows[0].keys()) if rows else [*dimensions, *[m.get("alias") or "value" for m in measures]]
        return {
            "dataset": dataset, "dataset_label": ds["label"],
            "columns": columns, "labels": labels, "rows": rows, "row_count": len(rows),
        }
    finally:
        eng.dispose()


_GRAPHDB_SESSION = requests.Session()
_GRAPH_ENTITY_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def graph_endpoint() -> str:
    base = os.getenv(
        "GRAPHDB_URL",
        "http://127.0.0.1:7201",
    ).rstrip("/")
    # On Windows, 'localhost' triggers a 2000ms IPv6 (::1) connect timeout before IPv4 fallback.
    if base.startswith("http://localhost:"):
        base = base.replace("http://localhost:", "http://127.0.0.1:", 1)

    repo = os.getenv(
        "GRAPHDB_REPOSITORY",
        "hydro-kg",
    )

    return f"{base}/repositories/{repo}"


def sparql(query: str) -> list[dict[str, Any]]:
    endpoint = graph_endpoint()
    response = _GRAPHDB_SESSION.post(
        endpoint,
        data={"query": query},
        headers={"Accept": "application/sparql-results+json"},
        timeout=20,
    )
    if response.status_code in (404, 405):
        response = _GRAPHDB_SESSION.get(
            endpoint,
            params={"query": query},
            headers={"Accept": "application/sparql-results+json"},
            timeout=20,
        )
    response.raise_for_status()
    bindings = response.json().get("results", {}).get("bindings", [])
    return [{k: v.get("value") for k, v in row.items()} for row in bindings]


def graph_summary() -> dict[str, Any]:
    global _GRAPH_SUMMARY_CACHE
    now = time.monotonic()
    with _CACHE_LOCK:
        g_hit = _GRAPH_SUMMARY_CACHE
    if g_hit and (now - g_hit[0]) < _CACHE_TTL_SECONDS:
        return g_hit[1]
    repo = os.getenv("GRAPHDB_REPOSITORY", "hydro-kg")

    try:
        graphs = sparql(
            """
            SELECT ?g (COUNT(*) AS ?count)
            WHERE {
              GRAPH ?g { ?s ?p ?o }
            }
            GROUP BY ?g
            ORDER BY DESC(?count)
            """
        )

        graph_counts = {
            str(row.get("g")): int(row.get("count") or 0)
            for row in graphs if row.get("g")
        }
        semantic = graph_counts.get(GRAPH_SEMANTIC, 0)
        provenance = graph_counts.get(GRAPH_PROVENANCE, 0)
        named_graph_triples = sum(graph_counts.values())
        hydro_reference_graph = "https://aiforenergy.kz/graph/hydro-reference"
        hydro_reference_triples = graph_counts.get(hydro_reference_graph, 0)

        structure_rows = sparql(f"""
            PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
            PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
            PREFIX owl: <http://www.w3.org/2002/07/owl#>
            SELECT ?instances ?classes ?domainRelations ?subclasses
            WHERE {{
              {{ SELECT (COUNT(DISTINCT ?entity) AS ?instances) WHERE {{
                GRAPH <{GRAPH_SEMANTIC}> {{
                  ?entity rdf:type ?class . ?class rdf:type owl:Class .
                  FILTER(?entity != ?class)
                }}
              }} }}
              {{ SELECT (COUNT(DISTINCT ?class) AS ?classes) WHERE {{
                GRAPH <{GRAPH_SEMANTIC}> {{ ?class rdf:type owl:Class }}
              }} }}
              {{ SELECT (COUNT(*) AS ?domainRelations) WHERE {{
                {{ SELECT DISTINCT ?s ?p ?o WHERE {{
                  GRAPH <{GRAPH_SEMANTIC}> {{
                    ?s ?p ?o .
                    ?s rdf:type ?sClass . ?sClass rdf:type owl:Class .
                    ?o rdf:type ?oClass . ?oClass rdf:type owl:Class .
                    FILTER(isIRI(?s) && isIRI(?o))
                    FILTER(?p NOT IN (rdf:type, rdfs:subClassOf, rdfs:label,
                                      rdfs:domain, rdfs:range))
                  }}
                }} }}
              }} }}
              {{ SELECT (COUNT(*) AS ?subclasses) WHERE {{
                {{ SELECT DISTINCT ?s ?o WHERE {{
                  GRAPH <{GRAPH_SEMANTIC}> {{ ?s rdfs:subClassOf ?o }}
                }} }}
              }} }}
            }}
        """)

        structure = structure_rows[0] if structure_rows else {}
        instance_count = int(structure.get("instances") or 0)
        ontology_class_count = int(structure.get("classes") or 0)
        domain_relation_count = int(structure.get("domainRelations") or 0)
        subclass_of_count = int(structure.get("subclasses") or 0)

        result = {
            "available": True,
            "status": "READY",
            "repository": repo,
            "endpoint": graph_endpoint(),
            "semantic_graph": GRAPH_SEMANTIC,
            "provenance_graph": GRAPH_PROVENANCE,
            "semantic_triples": semantic,
            "provenance_triples": provenance,
            "knowledge_triples": semantic + provenance,
            "application_knowledge_triples": semantic + provenance,
            "hydro_reference_triples": hydro_reference_triples,
            "named_graph_triples": named_graph_triples,
            "total_triples": named_graph_triples,
            # Backward-compatible fields now describe the ABox rather than
            # counting predicates, ontology terms and literal triples as data
            # entities/relations.
            "entity_count": instance_count,
            "relation_count": domain_relation_count,
            "entity_instances": instance_count,
            "relations": domain_relation_count,
            "instance_count": instance_count,
            "ontology_class_count": ontology_class_count,
            "domain_relation_count": domain_relation_count,
            "instance_of_count": instance_count,
            "subclass_of_count": subclass_of_count,
            "graphs": graphs,
        }
        with _CACHE_LOCK:
            _GRAPH_SUMMARY_CACHE = (time.monotonic(), result)
        return result

    except Exception as exc:
        return {
            "available": False,
            "status": "UNAVAILABLE",
            "repository": repo,
            "endpoint": graph_endpoint(),
            "semantic_graph": GRAPH_SEMANTIC,
            "provenance_graph": GRAPH_PROVENANCE,
            "semantic_triples": 0,
            "provenance_triples": 0,
            "knowledge_triples": 0,
            "application_knowledge_triples": 0,
            "hydro_reference_triples": 0,
            "named_graph_triples": None,
            "total_triples": None,
            "entity_count": 0,
            "relation_count": 0,
            "entity_instances": None,
            "relations": None,
            "instance_count": 0,
            "ontology_class_count": 0,
            "domain_relation_count": 0,
            "instance_of_count": 0,
            "subclass_of_count": 0,
            "graphs": [],
            "error": str(exc),
        }



def graph_explorer(limit: int = 400) -> dict[str, Any]:
    summary = graph_summary()
    if not summary.get("available"):
        return {**summary, "nodes": [], "edges": []}
    # Query the ABox and the small class hierarchy separately.  The previous
    # generic ``?s ?p ?o`` query discarded rdf:type, while admitting TBox
    # domain/range triples.  That made classes, predicates and instances look
    # like equivalent data nodes in the UI.
    type_rows = sparql(f"""
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX owl: <http://www.w3.org/2002/07/owl#>
SELECT DISTINCT ?s ?sLabel ?o ?oLabel WHERE {{
  GRAPH <{GRAPH_SEMANTIC}> {{
    ?s rdf:type ?o .
    ?o rdf:type owl:Class .
    FILTER(?s != ?o)
    FILTER NOT EXISTS {{
      ?s rdf:type ?moreSpecific .
      ?moreSpecific rdfs:subClassOf+ ?o .
      FILTER(?moreSpecific != ?o)
    }}
    OPTIONAL {{ ?s rdfs:label ?sLabel }}
    OPTIONAL {{ ?o rdfs:label ?oLabel }}
  }}
}} LIMIT {max(10, min(limit, 500))}
""")

    subclass_rows = sparql(f"""
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT DISTINCT ?s ?sLabel ?o ?oLabel WHERE {{
  GRAPH <{GRAPH_SEMANTIC}> {{
    ?s rdfs:subClassOf ?o .
    OPTIONAL {{ ?s rdfs:label ?sLabel }}
    OPTIONAL {{ ?o rdfs:label ?oLabel }}
  }}
}}
""")

    domain_rows = sparql(f"""
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX owl: <http://www.w3.org/2002/07/owl#>
SELECT DISTINCT ?s ?sLabel ?sType ?p ?o ?oLabel ?oType WHERE {{
  GRAPH <{GRAPH_SEMANTIC}> {{
    ?s ?p ?o .
    ?s rdf:type ?sType .
    ?o rdf:type ?oType .
    ?sType rdf:type owl:Class .
    ?oType rdf:type owl:Class .
    FILTER NOT EXISTS {{
      ?s rdf:type ?moreSpecificS .
      ?moreSpecificS rdfs:subClassOf+ ?sType .
      FILTER(?moreSpecificS != ?sType)
    }}
    FILTER NOT EXISTS {{
      ?o rdf:type ?moreSpecificO .
      ?moreSpecificO rdfs:subClassOf+ ?oType .
      FILTER(?moreSpecificO != ?oType)
    }}
    FILTER(isIRI(?s) && isIRI(?o))
    FILTER(?p NOT IN (rdf:type, rdfs:subClassOf, rdfs:label,
                      rdfs:domain, rdfs:range))
    OPTIONAL {{ ?s rdfs:label ?sLabel }}
    OPTIONAL {{ ?o rdfs:label ?oLabel }}
  }}
}} LIMIT {max(10, min(limit, 1000))}
""")
    nodes = {}
    edges = []
    seen_edges = set()

    def add_node(iri: str, label: str | None, type_iri: str | None, kind: str) -> None:
        candidate = {
            "id": iri,
            "label": label or short_iri(iri),
            "type": short_iri(type_iri) or ("OntologyClass" if kind == "ONTOLOGY_CLASS" else "Entity"),
            "kind": kind,
            "ontology_class": type_iri if kind == "INSTANCE" else iri,
        }
        current = nodes.get(iri)
        # An explicit ontology-class classification wins over incidental use.
        if current is None or kind == "ONTOLOGY_CLASS":
            nodes[iri] = candidate

    def add_edge(source: str, target: str, label: str, predicate: str, kind: str) -> None:
        key = (source, predicate, target)
        if key not in seen_edges:
            seen_edges.add(key)
            edges.append({
                "source": source,
                "target": target,
                "label": label,
                "predicate": predicate,
                "kind": kind,
            })

    for row in type_rows:
        s, o = row.get("s"), row.get("o")
        if not s or not o:
            continue
        add_node(s, row.get("sLabel"), o, "INSTANCE")
        add_node(o, row.get("oLabel"), o, "ONTOLOGY_CLASS")
        add_edge(s, o, "instanceOf", "http://www.w3.org/1999/02/22-rdf-syntax-ns#type", "INSTANCE_OF")

    for row in subclass_rows:
        s, o = row.get("s"), row.get("o")
        if not s or not o:
            continue
        add_node(s, row.get("sLabel"), s, "ONTOLOGY_CLASS")
        add_node(o, row.get("oLabel"), o, "ONTOLOGY_CLASS")
        add_edge(s, o, "subClassOf", "http://www.w3.org/2000/01/rdf-schema#subClassOf", "SUBCLASS_OF")

    for row in domain_rows:
        s, o, p = row.get("s"), row.get("o"), row.get("p")
        if not s or not o or not p:
            continue
        add_node(s, row.get("sLabel"), row.get("sType"), "INSTANCE")
        add_node(o, row.get("oLabel"), row.get("oType"), "INSTANCE")
        add_edge(s, o, humanize(short_iri(p)), p, "DOMAIN")
    return {**summary, "nodes": list(nodes.values()), "edges": edges}


ONTOLOGY_CLASS_IRI = re.compile(r"https://aiforenergy\.kz/ontology/[A-Za-z][A-Za-z0-9_-]*")


def _ontology_class_label(iri: str) -> str:
    if not ONTOLOGY_CLASS_IRI.fullmatch(iri):
        raise ValueError("Invalid ontology class IRI")
    rows = sparql(f"""
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX owl: <http://www.w3.org/2002/07/owl#>
SELECT ?label WHERE {{ GRAPH <{GRAPH_SEMANTIC}> {{
  <{iri}> rdf:type owl:Class . OPTIONAL {{ <{iri}> rdfs:label ?label }}
}} }} LIMIT 1
""")
    if not rows:
        raise ValueError("Ontology class is not present in the semantic graph")
    return rows[0].get("label") or short_iri(iri)


def graph_class_neighborhood(iri: str, limit: int = 120, depth: int = 1) -> dict[str, Any]:
    """Bounded asserted rdf:type and rdfs:subClassOf edges for an OWL class."""
    label = _ontology_class_label(iri)
    safe_limit = max(10, min(int(limit), 500))
    if depth not in (1, 2):
        raise ValueError("Depth must be 1 or 2")
    second_hop = f"""
    UNION {{ ?child rdfs:subClassOf <{iri}> . ?s rdf:type ?child .
            FILTER(STRSTARTS(STR(?s), "https://aiforenergy.kz/id/entity/"))
            BIND(rdf:type AS ?p) BIND(?child AS ?o) }}
    UNION {{ ?child rdfs:subClassOf <{iri}> . ?s rdfs:subClassOf ?child .
            BIND(rdfs:subClassOf AS ?p) BIND(?child AS ?o) }}
    UNION {{ <{iri}> rdfs:subClassOf ?parent . ?parent rdfs:subClassOf ?o .
            BIND(?parent AS ?s) BIND(rdfs:subClassOf AS ?p) }}
    """ if depth == 2 else ""
    rows = sparql(f"""
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX owl: <http://www.w3.org/2002/07/owl#>
SELECT DISTINCT ?s ?sLabel ?p ?o ?oLabel WHERE {{
  GRAPH <{GRAPH_SEMANTIC}> {{
    {{ ?s rdf:type <{iri}> .
       FILTER(STRSTARTS(STR(?s), "https://aiforenergy.kz/id/entity/"))
       BIND(rdf:type AS ?p) BIND(<{iri}> AS ?o) }}
    UNION {{ ?s rdfs:subClassOf <{iri}> .
             BIND(rdfs:subClassOf AS ?p) BIND(<{iri}> AS ?o) }}
    UNION {{ <{iri}> rdfs:subClassOf ?o .
             BIND(<{iri}> AS ?s) BIND(rdfs:subClassOf AS ?p) }}
    {second_hop}
    OPTIONAL {{ ?s rdfs:label ?sLabel }}
    OPTIONAL {{ ?o rdfs:label ?oLabel }}
    FILTER(STRSTARTS(STR(?s), "https://aiforenergy.kz/id/entity/") ||
           (STRSTARTS(STR(?s), "https://aiforenergy.kz/ontology/") &&
            EXISTS {{ ?s rdf:type owl:Class }}))
    FILTER(STRSTARTS(STR(?o), "https://aiforenergy.kz/ontology/") &&
           EXISTS {{ ?o rdf:type owl:Class }})
  }}
}} LIMIT {safe_limit + 1}
""")
    has_more = len(rows) > safe_limit
    rows = rows[:safe_limit]
    nodes: dict[str, dict[str, Any]] = {
        iri: {"id": iri, "label": label, "type": "OntologyClass",
              "kind": "ONTOLOGY_CLASS", "ontology_class": iri}
    }
    edges: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()
    for row in rows:
        source, target, predicate = row.get("s"), row.get("o"), row.get("p")
        if not source or not target or predicate not in (
            "http://www.w3.org/1999/02/22-rdf-syntax-ns#type",
            "http://www.w3.org/2000/01/rdf-schema#subClassOf",
        ):
            continue
        source_class = source.startswith("https://aiforenergy.kz/ontology/")
        for node_iri, node_label, is_class, node_type in (
            (source, row.get("sLabel"), source_class, target if predicate.endswith("#type") else None),
            (target, row.get("oLabel"), True, None),
        ):
            nodes.setdefault(node_iri, {
                "id": node_iri, "label": node_label or short_iri(node_iri),
                "type": "OntologyClass" if is_class else short_iri(node_type) or "Entity",
                "kind": "ONTOLOGY_CLASS" if is_class else "INSTANCE",
                "ontology_class": node_iri if is_class else node_type,
            })
        key = (source, predicate, target)
        if key not in seen:
            seen.add(key)
            kind = "INSTANCE_OF" if predicate.endswith("#type") else "SUBCLASS_OF"
            edges.append({"source": source, "target": target,
                          "predicate": predicate,
                          "label": "instanceOf" if kind == "INSTANCE_OF" else "subClassOf",
                          "kind": kind})
    return {"center": iri, "nodes": list(nodes.values()), "edges": edges,
            "shown_relations": len(edges), "has_more": has_more,
            "relation_limit": safe_limit, "depth": depth}


def graph_neighborhood(iri: str, limit: int = 120, depth: int = 1) -> dict[str, Any]:
    """Return the selected resource and its direct semantic neighbours."""
    if ONTOLOGY_CLASS_IRI.fullmatch(iri):
        return graph_class_neighborhood(iri, limit, depth)
    if not re.fullmatch(r"https://aiforenergy\.kz/id/entity/[A-Za-z0-9_-]+", iri):
        raise ValueError("Invalid IRI")
    safe_limit = max(10, min(int(limit), 500))
    if depth not in (1, 2):
        raise ValueError("Depth must be 1 or 2")
    second_hop = f"""
    UNION {{
      {{ {{ <{iri}> ?via ?middle . }} UNION {{ ?middle ?via <{iri}> . }} }}
      FILTER(isIRI(?middle))
      FILTER(?via NOT IN (rdf:type, rdfs:subClassOf, rdfs:label, rdfs:domain, rdfs:range))
      {{ {{ ?middle ?p ?o . BIND(?middle AS ?s) }} UNION
        {{ ?s ?p ?middle . BIND(?middle AS ?o) }} }}
    }}
    """ if depth == 2 else ""
    rows = sparql(f"""
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX owl: <http://www.w3.org/2002/07/owl#>
SELECT DISTINCT ?s ?sLabel ?sType ?p ?o ?oLabel ?oType WHERE {{
  GRAPH <{GRAPH_SEMANTIC}> {{
    {{ VALUES ?s {{ <{iri}> }} ?s ?p ?o . }}
    UNION
    {{ ?s ?p <{iri}> . VALUES ?o {{ <{iri}> }} }}
    {second_hop}
    FILTER(isIRI(?s) && isIRI(?o))
    FILTER((?p = rdf:type && ?s = <{iri}> && EXISTS {{ ?o rdf:type owl:Class }}) ||
           ?p NOT IN (rdf:type, rdfs:subClassOf, rdfs:label, rdfs:domain, rdfs:range))
    OPTIONAL {{ ?s rdf:type ?sType }}
    OPTIONAL {{ ?o rdf:type ?oType }}
    OPTIONAL {{ ?s rdfs:label ?sLabel }}
    OPTIONAL {{ ?o rdfs:label ?oLabel }}
  }}
}} LIMIT {safe_limit + 1}
""")
    has_more = len(rows) > safe_limit
    rows = rows[:safe_limit]
    nodes: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []
    seen_edges: set[tuple[str, str, str]] = set()
    for row in rows:
        source, target, predicate = row.get("s"), row.get("o"), row.get("p")
        if not source or not target or not predicate:
            continue
        for node_iri, label_key, type_key in (
            (source, "sLabel", "sType"),
            (target, "oLabel", "oType"),
        ):
            is_class = node_iri == target and predicate.endswith("#type")
            nodes.setdefault(node_iri, {
                "id": node_iri,
                "label": row.get(label_key) or short_iri(node_iri),
                "type": "OntologyClass" if is_class else short_iri(row.get(type_key)) or "Entity",
                "kind": "ONTOLOGY_CLASS" if is_class else "INSTANCE",
                "ontology_class": node_iri if is_class else row.get(type_key),
            })
        edge_key = (source, predicate, target)
        if edge_key not in seen_edges:
            seen_edges.add(edge_key)
            edges.append({
                "source": source,
                "target": target,
                "label": "instanceOf" if predicate.endswith("#type") else humanize(short_iri(predicate)),
                "predicate": predicate,
                "kind": "INSTANCE_OF" if predicate.endswith("#type") else "DOMAIN",
            })
    if iri not in nodes:
        detail = graph_entity(iri)
        nodes[iri] = {
            "id": iri,
            "label": detail["label"],
            "type": detail["type"],
            "kind": "INSTANCE",
            "ontology_class": None,
        }
    return {
        "center": iri, "nodes": list(nodes.values()), "edges": edges,
        "shown_relations": len(rows), "has_more": has_more,
        "relation_limit": safe_limit, "depth": depth,
    }


def graph_search(query: str, limit: int = 20, entity_type: str | None = None) -> dict[str, Any]:
    """Bounded, scoped label/alias/ID search; never exports the graph to a client."""
    query = str(query or "").strip()
    if len(query) < 2 or len(query) > 100:
        raise ValueError("Search query must contain 2..100 characters")
    if entity_type and not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,79}", entity_type):
        raise ValueError("Invalid entity type")
    safe_limit = max(1, min(int(limit), 30))
    literal = json.dumps(query.casefold(), ensure_ascii=False)
    russian_translit = str.maketrans({
        "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
        "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
        "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
        "ф": "f", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch",
        "ы": "y", "э": "e", "ю": "yu", "я": "ya", "ь": "", "ъ": "",
    })
    alternate = query.casefold().translate(russian_translit)
    alternate_literal = json.dumps(alternate, ensure_ascii=False)
    literals = [literal] + ([alternate_literal] if alternate != query.casefold() else [])
    search_filter = " || ".join(
        f'CONTAINS(LCASE(STR(COALESCE(?label, ""))), {value}) || '
        f'CONTAINS(LCASE(STR(COALESCE(?alias, ""))), {value}) || '
        f'CONTAINS(LCASE(STR(?entity)), {value})'
        for value in literals
    )
    type_filter = f'FILTER(STRENDS(STR(?type), "/{entity_type}"))' if entity_type else ""
    rows = sparql(f"""
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
SELECT DISTINCT ?entity ?label ?type WHERE {{
  GRAPH <{GRAPH_SEMANTIC}> {{
    ?entity rdf:type ?type .
    FILTER(STRSTARTS(STR(?entity), "https://aiforenergy.kz/id/entity/"))
    OPTIONAL {{ ?entity rdfs:label ?label }}
    OPTIONAL {{ ?entity skos:altLabel ?alias }}
    FILTER({search_filter})
    {type_filter}
  }}
}} LIMIT {safe_limit}
""")
    unique: dict[str, dict[str, str]] = {}
    for row in rows:
        iri = row.get("entity")
        if iri and iri not in unique:
            unique[iri] = {
                "iri": iri, "label": row.get("label") or short_iri(iri),
                "type": short_iri(row.get("type")), "canonical_id": short_iri(iri),
            }
    return {"query": query, "results": list(unique.values()), "limit": safe_limit}


def hydropost_observations(iri: str, limit: int = 60) -> dict[str, Any]:
    """Load the station time series from PostgreSQL for the graph inspector."""
    prefix = "https://aiforenergy.kz/id/entity/"
    if not iri.startswith(prefix):
        raise ValueError("Hydropost IRI must identify an entity")
    entity_id = iri[len(prefix):]
    if not re.fullmatch(r"[A-Za-z0-9_-]+", entity_id):
        raise ValueError("Invalid hydropost entity ID")

    today = date.today()
    window_start = date(today.year - 2, 1, 1)
    row_limit = max(1, min(int(limit), 300))
    eng = engine()
    try:
        with eng.connect() as conn:
            entity = conn.execute(
                text("SELECT entity_id, canonical_name, entity_type FROM dim_entity WHERE entity_id = :entity_id"),
                {"entity_id": entity_id},
            ).mappings().first()
            if entity is None:
                raise ValueError("Hydropost is not present in PostgreSQL")
            if str(entity["entity_type"]).lower() != "hydrological_station":
                raise ValueError("Selected entity is not a hydrological station")
            query_params = {
                "entity_id": entity_id,
                "window_start": window_start,
                "window_end": today,
            }
            coverage = conn.execute(text("""
                SELECT COUNT(*) AS total,
                       MIN(observation_date) AS earliest_date,
                       MAX(observation_date) AS latest_date
                FROM fact_observation
                WHERE entity_id = :entity_id
                  AND observation_date BETWEEN :window_start AND :window_end
            """), query_params).mappings().one()
            observations = [dict(row) for row in conn.execute(text("""
                SELECT f.observation_date, p.parameter_name,
                       f.value_numeric, f.value_text,
                       COALESCE(f.unit, p.canonical_unit) AS unit
                FROM fact_observation f
                JOIN dim_parameter p ON p.parameter_id = f.parameter_id
                WHERE f.entity_id = :entity_id
                  AND f.observation_date BETWEEN :window_start AND :window_end
                ORDER BY f.observation_date DESC, p.parameter_name
                LIMIT :limit
            """), {**query_params, "limit": row_limit}).mappings()]
        return {
            "entity_id": entity_id,
            "station_name": entity["canonical_name"],
            "source": "PostgreSQL",
            "window_start": window_start,
            "window_end": today,
            "total": int(coverage["total"] or 0),
            "earliest_date": coverage["earliest_date"],
            "latest_date": coverage["latest_date"],
            "observations": observations,
        }
    finally:
        eng.dispose()


def graph_entity(iri: str) -> dict[str, Any]:
    is_class = bool(ONTOLOGY_CLASS_IRI.fullmatch(iri))
    if not is_class and not re.fullmatch(r"https://aiforenergy\.kz/id/entity/[A-Za-z0-9_-]+", iri):
        raise ValueError("Invalid IRI")
    now = time.monotonic()
    with _CACHE_LOCK:
        hit = _GRAPH_ENTITY_CACHE.get(iri)
    if hit and (now - hit[0]) < _CACHE_TTL_SECONDS:
        return hit[1]
    class_label = _ontology_class_label(iri) if is_class else None
    rows = sparql(f"""
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?p ?o ?oLabel WHERE {{
  GRAPH <{GRAPH_SEMANTIC}> {{
    <{iri}> ?p ?o .
    OPTIONAL {{ ?o rdfs:label ?oLabel }}
  }}
}} ORDER BY ?p LIMIT 300
""")
    incoming = sparql(f"""
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?s ?sLabel ?p WHERE {{
  GRAPH <{GRAPH_SEMANTIC}> {{
    ?s ?p <{iri}> .
    OPTIONAL {{ ?s rdfs:label ?sLabel }}
  }}
}} LIMIT 150
""")
    props = []
    label = class_label or short_iri(iri)
    entity_type = "OntologyClass" if is_class else "Entity"
    for row in rows:
        p, o = row.get("p") or "", row.get("o")
        display = row.get("oLabel") or (short_iri(o) if isinstance(o, str) and o.startswith(("http://", "https://")) else o)
        props.append({"predicate": p, "label": humanize(short_iri(p)), "value": o, "display_value": display})
        if p.endswith("#label"):
            label = str(display)
        if p.endswith("#type") and not is_class:
            entity_type = short_iri(str(o))
    payload = {
        "iri": iri, "label": label, "type": entity_type,
        "kind": "ONTOLOGY_CLASS" if is_class else "INSTANCE", "properties": props,
        "incoming": [{
            "subject": r.get("s"),
            "subject_label": r.get("sLabel") or short_iri(r.get("s")),
            "predicate_label": humanize(short_iri(r.get("p"))),
        } for r in incoming],
    }
    with _CACHE_LOCK:
        if len(_GRAPH_ENTITY_CACHE) > 512:
            _GRAPH_ENTITY_CACHE.clear()
        _GRAPH_ENTITY_CACHE[iri] = (time.monotonic(), payload)
    return payload


def overview() -> dict[str, Any]:
    c = catalog(include_counts=True)
    return {
        "dwh": {"available": True, "tables": c["table_count"], "views": c["view_count"], "total_rows": c["total_rows"]},
        "graph": graph_summary(),
    }
