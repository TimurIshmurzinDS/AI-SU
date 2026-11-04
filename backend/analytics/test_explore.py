"""Real SQLite queries: bounds, identifiers, scopes and analytical correctness."""
import importlib

import pytest
from sqlalchemy import create_engine, text

from backend.analytics import service


@pytest.fixture
def warehouse(monkeypatch, tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'warehouse.sqlite'}", connect_args={"check_same_thread": False})
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE observations (id INTEGER, parameter TEXT, unit TEXT, value REAL, observed_at TEXT, station TEXT)"))
        conn.execute(text("INSERT INTO observations VALUES (:id, :parameter, :unit, :value, :observed_at, :station)"), [
            dict(id=i, parameter=p, unit=u, value=v, observed_at=f"2026-01-0{i}", station=s)
            for i, p, u, v, s in [(1, "area", "km2", 0, "A"), (2, "area", "km2", 10, "A"),
                                     (3, "area", "km2", None, "A"), (4, "area", "m2", 100, "A"),
                                     (5, "flow", "m3/s", 5, "B"), (6, "area", "km2", float("inf"), "B")]
        ])
    columns = [{"name": n, "kind": k, "label": n} for n, k in
               [("id", "numeric"), ("parameter", "text"), ("unit", "text"), ("value", "numeric"), ("observed_at", "datetime"), ("station", "text")]]
    monkeypatch.setattr(service, "catalog", lambda **_: {"datasets": [{"name": "observations", "columns": columns}]})
    monkeypatch.setattr(service, "engine", lambda: engine)
    yield engine
    engine.dispose()


def explore(payload):
    module = importlib.import_module("backend.analytics.explore")
    return module.explore(payload)


def test_full_statistics_are_not_preview_and_keep_zero_missing_and_units_separate(warehouse):
    result = explore({"dataset": "observations", "fields": ["value"], "limit": 1})
    assert result["total_rows"] == 6
    assert len(result["rows"]) == 1
    assert result["statistics"]["scope"] == "full_filter"
    assert result["group_fields"] == ["parameter", "unit"]
    area = next(g for g in result["statistics"]["groups"] if g["group"] == {"parameter": "area", "unit": "km2"})
    stats = area["fields"]["value"]
    assert area["row_count"] == 4
    assert stats == {"count": 2, "missing": 1, "non_finite": 1, "min": 0, "max": 10,
                     "mean": 5, "median": 5, "std": 5, "q25": 2.5, "q75": 7.5}
    assert result["spec"]["dataset"] == "observations"


def test_selected_indices_are_explicit_preview_subset(warehouse):
    result = explore({"dataset": "observations", "fields": ["id", "value"], "limit": 2, "offset": 1,
                      "order_by": [{"field": "id", "direction": "asc"}], "selected_indices": [0]})
    assert [r["id"] for r in result["rows"]] == [2, 3]
    assert result["selection"]["scope"] == "selected_preview_rows"
    assert result["selection"]["row_count"] == 1
    assert result["selection"]["groups"][0]["fields"]["value"]["mean"] == 10
    assert result["total_rows"] == 6


@pytest.mark.parametrize("aggregate_limit", [3, 20_000])
def test_numeric_identifiers_remain_in_preview_but_not_measurement_statistics(warehouse, monkeypatch, aggregate_limit):
    module = importlib.import_module("backend.analytics.explore")
    monkeypatch.setattr(module, "MAX_EXACT_ROWS", aggregate_limit)
    with warehouse.begin() as conn:
        conn.execute(text("ALTER TABLE observations ADD COLUMN post_code INTEGER"))
        conn.execute(text("UPDATE observations SET post_code = 14002"))
    original = service.catalog()["datasets"][0]
    original["columns"].append({"name": "post_code", "kind": "numeric", "label": "Post code"})
    monkeypatch.setattr(service, "catalog", lambda **_: {"datasets": [original]})
    result = explore({"dataset": "observations", "fields": ["id", "post_code", "value"],
                      "order_by": [{"field": "id"}], "selected_indices": [0]})
    assert result["rows"][0]["id"] == 1
    assert result["rows"][0]["post_code"] == 14002
    assert result["numeric_fields"] == ["value"]
    assert result["excluded_numeric_identifiers"] == ["id", "post_code"]
    assert all(set(g["fields"]) == {"value"} for g in result["statistics"]["groups"])
    assert set(result["selection"]["groups"][0]["fields"]) == {"value"}


@pytest.mark.parametrize("payload", [
    {"dataset": "observations; DROP TABLE observations"},
    {"dataset": "observations", "fields": ["value) FROM observations--"]},
    {"dataset": "observations", "filters": [{"field": "station", "operator": "sql", "value": "A"}]},
    {"dataset": "observations", "order_by": [{"field": "bad"}]},
    {"dataset": "observations", "limit": 501},
    {"dataset": "observations", "offset": -1},
    {"dataset": "observations", "fields": []},
    {"dataset": "observations", "sql": "SELECT * FROM observations"},
    {"dataset": "observations", "selected_indices": [999]},
    {"dataset": "observations", "filters": [{"field": "value", "operator": []}]},
    {"dataset": "observations", "order_by": [{"field": "id", "direction": []}]},
])
def test_rejects_unvalidated_query_inputs(warehouse, payload):
    with pytest.raises(ValueError):
        explore(payload)


def test_filters_are_bound_values_not_executable_sql(warehouse):
    result = explore({"dataset": "observations", "fields": ["value"],
                      "filters": [{"field": "station", "operator": "eq", "value": "A' OR 1=1 --"}]})
    assert result["total_rows"] == 0
    assert result["rows"] == []
    assert "A' OR" not in result["query"]["sql"]
    assert "A' OR" in result["query"]["parameters"]["f0"]
    assert warehouse.connect().execute(text("SELECT COUNT(*) FROM observations")).scalar() == 6


def test_range_filters_empty_results_and_nulls(warehouse):
    result = explore({"dataset": "observations", "fields": ["value"], "filters": [
        {"field": "observed_at", "operator": "gte", "value": "2026-01-02"},
        {"field": "observed_at", "operator": "lte", "value": "2026-01-03"}]})
    assert result["total_rows"] == 2
    assert result["statistics"]["groups"][0]["fields"]["value"]["missing"] == 1


def test_large_population_keeps_full_aggregates_and_explicitly_omits_quantiles(warehouse, monkeypatch):
    module = importlib.import_module("backend.analytics.explore")
    monkeypatch.setattr(module, "MAX_EXACT_ROWS", 3)
    result = explore({"dataset": "observations", "fields": ["value"], "limit": 1})
    assert result["total_rows"] == 6
    assert result["statistics"]["status"] == "available"
    assert result["statistics"]["distribution_status"] == "exact_row_limit_exceeded"
    area = next(g for g in result["statistics"]["groups"] if g["group"] == {"parameter": "area", "unit": "km2"})
    assert area["fields"]["value"]["mean"] == 5
    assert area["fields"]["value"]["count"] == 2
    assert area["fields"]["value"]["median"] is None


def test_route_requires_authentication():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.analytics.routes import router
    app = FastAPI()
    app.include_router(router)
    response = TestClient(app).post("/api/analytics/explore", json={"dataset": "observations"})
    assert response.status_code == 401


def test_preview_marks_nonfinite_cells_without_converting_them_to_missing(warehouse):
    result = explore({"dataset": "observations", "fields": ["id", "value"], "order_by": [{"field": "id"}]})
    assert result["rows"][5]["value"] is None
    assert result["non_finite_cells"] == [{"index": 5, "fields": ["value"]}]


def test_large_finite_values_do_not_overflow_mean_or_median(warehouse):
    with warehouse.begin() as conn:
        conn.execute(text("UPDATE observations SET value = 1e308 WHERE id IN (1, 2)"))
    result = explore({"dataset": "observations", "fields": ["value"], "filters": [{"field": "id", "operator": "lte", "value": 2}]})
    stats = result["statistics"]["groups"][0]["fields"]["value"]
    assert stats["mean"] == 1e308
    assert stats["median"] == 1e308
    assert stats["std"] == 0


def test_contains_treats_percent_and_underscore_as_literal(warehouse):
    with warehouse.begin() as conn:
        conn.execute(text("UPDATE observations SET station = 'A_100%' WHERE id = 1"))
    result = explore({"dataset": "observations", "fields": ["id"],
                      "filters": [{"field": "station", "operator": "contains", "value": "_100%"}]})
    assert result["total_rows"] == 1
    assert result["rows"][0]["id"] == 1
