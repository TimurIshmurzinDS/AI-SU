"""Bounded, read-only warehouse exploration. Browser input is never SQL."""
from __future__ import annotations

import hashlib
import json
import math
import statistics
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import text

from . import service

MAX_EXACT_ROWS = 20_000
MAX_GROUPS = 200
GROUP_NAMES = {"parameter", "parameter_id", "parameter_name", "parameter_code", "metric", "metric_id", "metric_name", "metric_code",
               "unit", "unit_code", "unit_name", "unit_id", "canonical_unit", "measurement_unit", "method_version"}


def clean(value):
    if isinstance(value, (float, Decimal)):
        return float(value) if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def _quantile(values, p):
    index = (len(values) - 1) * p
    lo, hi = math.floor(index), math.ceil(index)
    return values[lo] * (1 - (index - lo)) + values[hi] * (index - lo)


def _profile(rows, numeric, group_fields):
    buckets = {}
    for row in rows:
        key = tuple(row[f] for f in group_fields)
        buckets.setdefault(key, []).append(row)
    groups = []
    for key, members in buckets.items():
        fields = {}
        for field in numeric:
            values = sorted(float(r[field]) for r in members if r[field] is not None and math.isfinite(r[field]))
            count = len(values)
            fields[field] = {"count": count, "missing": sum(r[field] is None for r in members),
                             "non_finite": sum(r[field] is not None and not math.isfinite(r[field]) for r in members),
                             "min": min(values) if count else None, "max": max(values) if count else None,
                             "mean": statistics.mean(values) if count else None,
                             "median": _quantile(values, .5) if count else None,
                             "std": statistics.pstdev(values) if count else None,
                             "q25": _quantile(values, .25) if count else None,
                             "q75": _quantile(values, .75) if count else None}
        groups.append({"group": dict(zip(group_fields, key)), "row_count": len(members), "fields": fields})
    return groups


def explore(payload: dict):
    allowed = {"dataset", "fields", "filters", "order_by", "limit", "offset", "selected_indices"}
    if not isinstance(payload, dict) or set(payload) - allowed:
        raise ValueError("Unsupported exploration properties")
    dataset = next((d for d in service.catalog(include_counts=False)["datasets"] if d["name"] == payload.get("dataset")), None)
    if dataset is None:
        raise ValueError("Unknown dataset")
    columns = {c["name"]: c for c in dataset["columns"]}
    fields = payload.get("fields", list(columns)[:12])
    if not isinstance(fields, list) or not 1 <= len(fields) <= 40 or any(not isinstance(f, str) or f not in columns for f in fields):
        raise ValueError("Select 1–40 catalogue fields")
    fields = list(dict.fromkeys(fields))
    for name, default, lower, upper in [("limit", 50, 1, 500), ("offset", 0, 0, 1_000_000)]:
        val = payload.get(name, default)
        if type(val) is not int or not lower <= val <= upper:
            raise ValueError(f"Invalid {name}")
    limit, offset = payload.get("limit", 50), payload.get("offset", 0)
    filters, order = payload.get("filters", []), payload.get("order_by", [])
    if not isinstance(filters, list) or len(filters) > 20 or not isinstance(order, list) or len(order) > 8:
        raise ValueError("Too many filters or ordering fields")
    selected = payload.get("selected_indices", [])
    if not isinstance(selected, list) or len(selected) > limit or any(type(i) is not int or i < 0 or i >= limit for i in selected):
        raise ValueError("Invalid preview selection")
    groups = [name for name in columns if name in GROUP_NAMES]
    preview_fields = list(dict.fromkeys(fields + groups))
    # Physical SQL types do not make identifiers into quantitative measures.
    # Keep codes/keys selectable, sortable and filterable, but never average them.
    identifiers = [f for f in fields if columns[f]["kind"] == "numeric" and (
        f.lower() in {"id", "code"} or f.lower().endswith(("_id", "_code"))
        or columns[f].get("primary_key")
    )]
    numeric = [f for f in fields if columns[f]["kind"] == "numeric" and f not in identifiers]
    eng = service.engine()
    try:
        quote = lambda name: service.q(eng, name)
        def field_name(name):
            if not isinstance(name, str) or name not in columns:
                raise ValueError("Unknown field")
            return quote(name)
        clauses, params = [], {}
        symbols = {"eq": "=", "ne": "<>", "gt": ">", "gte": ">=", "lt": "<", "lte": "<="}
        for index, filt in enumerate(filters):
            if not isinstance(filt, dict) or set(filt) - {"field", "operator", "value"}:
                raise ValueError("Invalid filter")
            column, op, value = field_name(filt.get("field")), filt.get("operator"), filt.get("value")
            if not isinstance(op, str):
                raise ValueError("Unsupported filter operator")
            key = f"f{index}"
            if op in {"is_null", "not_null"}:
                clauses.append(f"{column} IS {'NOT ' if op == 'not_null' else ''}NULL")
            elif op in symbols or op == "contains":
                if not isinstance(value, (str, int, float, bool)) or isinstance(value, float) and not math.isfinite(value) or isinstance(value, str) and len(value) > 2000:
                    raise ValueError("Invalid filter value")
                if op == "contains":
                    # Literal substring, not user-controlled LIKE wildcards.
                    escaped = str(value).replace("!", "!!").replace("%", "!%").replace("_", "!_")
                    clauses.append(f"LOWER(CAST({column} AS TEXT)) LIKE LOWER(:{key}) ESCAPE '!'")
                    params[key] = f"%{escaped}%"
                else:
                    clauses.append(f"{column} {symbols[op]} :{key}")
                    params[key] = value
            else:
                raise ValueError("Unsupported filter operator")
        ordering, ordered = [], set()
        for item in order:
            if not isinstance(item, dict) or set(item) - {"field", "direction"} or not isinstance(item.get("direction", "asc"), str) or item.get("direction", "asc") not in {"asc", "desc"}:
                raise ValueError("Invalid order")
            ordering.append(f"{field_name(item.get('field'))} {item.get('direction', 'asc').upper()}")
            ordered.add(item["field"])
        # Deterministic values even on views without a declared primary key.
        ordering += [f"{quote(f)} ASC" for f in preview_fields if f not in ordered and columns[f]["kind"] != "json"]
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        source = f" FROM {quote(dataset['name'])}{where}"
        projection = ", ".join(map(quote, preview_fields))
        preview_sql = f"SELECT {projection}{source}" + (" ORDER BY " + ", ".join(ordering) if ordering else "") + " LIMIT :limit OFFSET :offset"
        spec = {"dataset": dataset["name"], "fields": fields, "filters": filters, "order_by": order,
                "limit": limit, "offset": offset, "selected_indices": sorted(set(selected))}
        with eng.connect() as conn:
            # Count, grouped aggregates and preview share a stable read snapshot.
            if eng.dialect.name == "postgresql":
                conn.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
                conn.execute(text("SET LOCAL statement_timeout = '15000ms'"))
            else:
                conn.execute(text("BEGIN"))
            total = int(conn.execute(text("SELECT COUNT(*)" + source), params).scalar_one())
            rows = [dict(row) for row in conn.execute(text(preview_sql), params | {"limit": limit, "offset": offset}).mappings()]
            if any(i >= len(rows) for i in selected):
                raise ValueError("Selected row is outside this preview")
            distribution = "exact" if total <= MAX_EXACT_ROWS else "exact_row_limit_exceeded"
            if total <= MAX_EXACT_ROWS:
                stats_projection = ", ".join(map(quote, list(dict.fromkeys(groups + numeric)))) or "1 AS _row"
                all_rows = [dict(row) for row in conn.execute(text(f"SELECT {stats_projection}{source}"), params).mappings()]
                profiles = _profile(all_rows, numeric, groups)
                group_count = len(profiles)
                profiles = profiles[:MAX_GROUPS]
            else:
                aggregates = [*(quote(g) for g in groups), "COUNT(*) AS _rows"]
                for idx, f in enumerate(numeric):
                    col = quote(f)
                    valid = f"CASE WHEN {col} BETWEEN -1.7976931348623157e308 AND 1.7976931348623157e308 THEN {col} END"
                    aggregates += [f"COUNT({valid}) AS n{idx}", f"SUM(CASE WHEN {col} IS NULL THEN 1 ELSE 0 END) AS m{idx}",
                                   f"MIN({valid}) AS lo{idx}", f"MAX({valid}) AS hi{idx}", f"AVG({valid}) AS avg{idx}"]
                group_sql = " GROUP BY " + ", ".join(map(quote, groups)) if groups else ""
                group_count = int(conn.execute(text("SELECT COUNT(*) FROM (SELECT 1" + source + group_sql + ") AS grouped"), params).scalar_one())
                grouped = conn.execute(text("SELECT " + ", ".join(aggregates) + source + group_sql +
                                            (" ORDER BY " + ", ".join(map(quote, groups)) if groups else "") + " LIMIT :group_limit"), params | {"group_limit": MAX_GROUPS}).mappings()
                profiles = [{"group": {g: row[g] for g in groups}, "row_count": row["_rows"], "fields": {
                    f: {"count": row[f"n{i}"], "missing": row[f"m{i}"], "non_finite": row["_rows"] - row[f"n{i}"] - row[f"m{i}"],
                        "min": row[f"lo{i}"], "max": row[f"hi{i}"], "mean": row[f"avg{i}"],
                        "median": None, "std": None, "q25": None, "q75": None} for i, f in enumerate(numeric)}} for row in grouped]
        result = {"dataset": dataset["name"], "columns": preview_fields, "rows": rows, "total_rows": total,
                  "non_finite_cells": [{"index": i, "fields": bad} for i, row in enumerate(rows)
                                       if (bad := [f for f in numeric if row[f] is not None and not math.isfinite(row[f])])],
                  "group_fields": groups, "numeric_fields": numeric,
                  "excluded_numeric_identifiers": identifiers, "spec": spec,
                  "datetime_fields": [f for f in fields if columns[f]["kind"] == "datetime"],
                  "statistics": {"scope": "full_filter", "status": "available", "row_count": total, "groups": profiles,
                                 "group_count": group_count, "groups_truncated": group_count > MAX_GROUPS,
                                 "distribution_status": distribution},
                  "selection": {"scope": "selected_preview_rows", "row_count": len(set(selected)),
                                "groups": _profile([rows[i] for i in sorted(set(selected))], numeric, groups)},
                  "method": {"version": "explore-v1", "mean": "finite arithmetic mean", "std": "population (ddof=0)",
                             "quantiles": "linear interpolation (n-1)p", "exact_distribution_limit": MAX_EXACT_ROWS,
                             "group_limit": MAX_GROUPS},
                  "warnings": ["SOURCE_LICENCE_NOT_VERIFIED_BY_EXPLORER"],
                  "generated_at": datetime.now(timezone.utc).isoformat(),
                  "query": {"sql": preview_sql, "parameters": params | {"limit": limit, "offset": offset}}}
        result = clean(result)
        result["snapshot_sha256"] = hashlib.sha256(json.dumps(result, sort_keys=True, default=str).encode()).hexdigest()
        return result
    finally:
        eng.dispose()
