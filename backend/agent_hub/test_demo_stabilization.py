from backend.agent_hub import decision
from backend.agent_hub import decision_pipeline as pipeline


def test_authentication_failure_is_persisted_as_controlled_report(monkeypatch):
    monkeypatch.setenv("DECISION_AGENT_MODE", "legacy_pipeline")
    class AuthenticationError(Exception):
        pass

    class BrokenPipeline:
        runtime = type("Runtime", (), {"provider": "anthropic", "model": "test-model"})()

        def __init__(self, runtime=None):
            pass

        def run(self, question):
            raise AuthenticationError("secret provider response must not leak")

    saved = []

    def fake_insert_report(**kwargs):
        saved.append(kwargs)
        return {"id": 42, **kwargs}

    monkeypatch.setattr(decision, "DecisionPipeline", BrokenPipeline)
    monkeypatch.setattr(decision, "insert_report", fake_insert_report)
    report = decision.create_decision_report(question="general query", user_id=1, thread_id=8)
    assert report["id"] == 42
    assert report["content_json"]["decision_state"] == "LLM_AUTHENTICATION_FAILED"
    assert "Ошибка авторизации LLM-провайдера" in report["content_markdown"]
    assert "источников данных" not in report["content_markdown"]
    assert "secret provider response" not in report["content_markdown"]
    assert saved[0]["status"] == "failed"


def test_water_2026_query_keeps_scoped_evidence_without_llm(monkeypatch):
    def fake_sql(sql, *, limit):
        assert "vw_hydropost_observations" in sql
        if "EXTRACT(MONTH" in sql:
            rows = [{"month": 3, "parameter_name": "discharge", "unit": "m3/s",
                     "numeric_count": 8, "average_value": 12.0,
                     "minimum_value": 10.0, "maximum_value": 14.0}]
        elif "GROUP BY station_name" in sql:
            rows = [{"station_name": "Иле - аул Жидели", "water_object_name": "Иле",
                     "record_count": 8, "observation_days": 4, "parameter_count": 1,
                     "first_date": "2026-03-01", "last_date": "2026-09-07"}]
        else:
            rows = [{"parameter_name": "discharge", "unit": "m3/s",
                     "record_count": 8, "entity_count": 2, "observation_days": 4,
                     "minimum_value": 10.0, "average_value": 12.0, "maximum_value": 14.0,
                     "first_date": "2026-03-01", "last_date": "2026-09-07"}]
        return {"rows": rows}

    monkeypatch.setattr(pipeline, "run_readonly_sql", fake_sql)
    result = pipeline._water_2026_summary("Сделай анализ водных ресурсов на 2026 год")
    assert result["decision_state"] == "PARTIAL"
    assert result["metadata"]["llm_usage"] == "none_deterministic_path"
    assert result["evidence"]["dwh"]["sql_results"][0]["result"]["rows"][0]["record_count"] == 8
    assert "2026-09-07" in result["report"]


def test_annual_water_analysis_supports_2025_and_returns_user_answer_first(monkeypatch):
    def fake_sql(sql, *, limit):
        if "EXTRACT(MONTH" in sql:
            rows = [{"month": 3, "parameter_name": "water_level", "unit": "cm",
                     "numeric_count": 3, "average_value": 101.0,
                     "minimum_value": 99.0, "maximum_value": 103.0}]
        elif "GROUP BY station_name" in sql:
            rows = [{"station_name": "Пост A", "water_object_name": "Иле",
                     "record_count": 3, "observation_days": 3, "parameter_count": 1,
                     "first_date": "2025-03-01", "last_date": "2025-03-03"}]
        else:
            rows = [{"parameter_name": "water_level", "unit": "cm",
                     "record_count": 3, "entity_count": 1, "observation_days": 3,
                     "minimum_value": 99.0, "average_value": 101.0, "maximum_value": 103.0,
                     "first_date": "2025-03-01", "last_date": "2025-03-03"}]
        return {"rows": rows}

    monkeypatch.setattr(pipeline, "run_readonly_sql", fake_sql)
    result = pipeline._water_2026_summary("Сделай анализ водных ресурсов на 2025 год")
    assert result["report"].startswith("# Фактический ответ")
    assert "2025" in result["report"]
    assert "# Технические детали" in result["report"]
    assert result["metadata"]["retrieval"] == "deterministic_annual_water_analysis"


def test_hpp_inventory_uses_canonical_topology_instead_of_raw_graph_labels(monkeypatch):
    monkeypatch.setattr(pipeline, "run_readonly_sql", lambda sql, limit: {"rows": [
        {"facility_name": "ГЭС A", "river_name": "Иле", "reservoir_name": None,
         "region_name": "Алматы", "capacity_mw": 10.0, "status": "operating"},
        {"facility_name": "ГЭС B", "river_name": None, "reservoir_name": None,
         "region_name": "Жетісу", "capacity_mw": None, "status": None},
    ]})
    result = pipeline._hpp_inventory_summary(
        "Какие ГЭС есть в Иле-Балхашском бассейне и на каких реках они расположены?"
    )
    assert result["decision_state"] == "PARTIAL"
    assert result["report"].startswith("# Фактический ответ")
    assert "ГЭС A" in result["report"] and "река: Иле" in result["report"]
    assert "1 из 2" in result["report"]

    linked = pipeline._hpp_inventory_summary(
        "Какие ГЭС Иле-Балхашского бассейна связаны с подтверждёнными реками?"
    )
    assert "С подтверждёнными реками связаны **1 ГЭС**" in linked["report"]
    assert "ГЭС A" in linked["report"]
    assert "**ГЭС B**" not in linked["report"]


def test_river_inventory_does_not_require_numeric_or_causal_evidence(monkeypatch):
    monkeypatch.setattr(pipeline, "run_readonly_sql", lambda sql, limit: {"rows": [
        {"entity_type": "river", "canonical_name": "Иле", "status": "ACTIVE",
         "scope_name": "Ile-Balkhash"},
        {"entity_type": "river", "canonical_name": "Шарын", "status": "ACTIVE",
         "scope_name": "Ile-Balkhash"},
    ]})
    result = pipeline._water_object_inventory_summary("Какие есть реки в бассене?")
    assert result["decision_state"] == "ANSWER"
    assert "Реки — 2" in result["report"]
    assert "Иле" in result["report"] and "Шарын" in result["report"]
    assert {item["evidence_type"] for item in result["evidence"]["adaptive_evidence"]["requirements"]} == {
        "WATER_RESOURCE_DATA", "PROVENANCE",
    }


def test_dataset_analysis_profiles_live_stores_instead_of_sample_rows(monkeypatch):
    monkeypatch.setattr("backend.agent_hub.profiler.platform_snapshot", lambda: {
        "dwh": {"status": "ok", "tables": 24, "views": 25,
                "counts": {"dim_entity": 228, "dim_source": 14, "dim_document": 20,
                           "fact_observation": 1000, "bridge_hpp_hydrology_station": 15},
                "view_counts": {"vw_hydro_scope_entities": 228,
                                "vw_hydro_scope_observations": 900,
                                "vw_hydropower_generation_registry": 172}},
        "graph": {"status": "ok", "semantic_triples": 100, "provenance_triples": 200,
                  "knowledge_triples_total": 300},
    })
    monkeypatch.setattr("backend.agent_hub.profiler.observation_stats", lambda: {
        "fact_observation": 1000, "hydrological_stations": 28, "parameters": 5,
        "hydropost_parameters": {"discharge": 400, "water_level": 600},
    })
    result = pipeline._dataset_analysis_summary("Сделай анализ датасета")
    assert result["decision_state"] == "ANSWER"
    assert "1 000" not in result["report"] or "1000" in result["report"]
    assert "Semantic triples: 100" in result["report"]
    assert result["metadata"]["retrieval"] == "deterministic_dataset_profile"


def test_ili_discharge_dynamics_is_monthly_and_period_bounded(monkeypatch):
    captured = []
    def fake_sql(sql, *, limit):
        captured.append(sql)
        return {"rows": [{"month_start": "2024-03-01", "unit": "m3/s",
                          "observation_count": 85, "station_count": 4,
                          "average_discharge": 277.76, "minimum_discharge": 1.94,
                          "maximum_discharge": 435.0}]}
    monkeypatch.setattr(pipeline, "run_readonly_sql", fake_sql)
    result = pipeline._ili_discharge_dynamics_summary(
        "Покажи динамику расхода воды по гидропостам реки Или за 2024 год."
    )
    assert result["decision_state"] == "PARTIAL"
    assert "за 2024" in result["report"]
    assert "277.76 m3/s" in result["report"]
    assert "DATE '2024-01-01'" in captured[0] and "DATE '2025-01-01'" in captured[0]


def test_water_resources_overview_and_balance_are_intent_specific(monkeypatch):
    def fake_sql(sql, *, limit):
        if "FROM vw_hydro_scope_entities" in sql:
            rows = [{"entity_type": "river", "entity_count": 56},
                    {"entity_type": "reservoir", "entity_count": 4}]
        elif "GROUP BY parameter_name, unit" in sql:
            rows = [{"parameter_name": "discharge", "unit": "m3/s",
                     "observation_count": 1000, "station_count": 5,
                     "period_start": "2024-03-04", "period_end": "2026-09-07"}]
        elif "FROM vw_hydropost_observations" in sql:
            rows = [{"observation_count": 64991, "station_count": 28,
                     "parameter_count": 5, "period_start": "2024-03-04",
                     "period_end": "2026-09-07"}]
        else:
            raise AssertionError(sql)
        return {"row_count": len(rows), "rows": rows}

    monkeypatch.setattr(pipeline, "run_readonly_sql", fake_sql)
    overview = pipeline._water_resources_overview_summary("Что можешь рассказать по водным ресурсам?")
    balance = pipeline._water_resources_overview_summary(
        "Что можешь рассказать по водному балансу и водным ресурсам?"
    )
    assert overview["decision_state"] == "ANSWER"
    assert balance["decision_state"] == "PARTIAL"
    assert "64991" in overview["report"]
    assert "причинность" not in overview["report"].casefold()
    assert "неполноту текущего аналитического evidence" in balance["report"]


def test_ili_station_ranking_uses_stable_dwh_view_and_exact_canonical_graph_id(monkeypatch):
    station_id = "ent_452b5b8d27ea5952af6c42aeeb6a84ab"
    sql_calls = []
    graph_calls = []

    def fake_sql(sql, *, limit):
        sql_calls.append(sql)
        assert "vw_hydropost_observations" in sql
        assert "NULLIF(value_text, '') IS NOT NULL" in sql
        assert "AS observation_count" in sql
        return {"row_count": 2, "rows": [
            {"entity_id": station_id, "post_code": 14017,
             "station_name": "Иле - аул Жидели", "water_object_name": "Иле",
             "basin": "Ili-Balkhash Basin", "latitude": 45.2557, "longitude": 74.1916,
             "observation_count": 1005, "total_measurement_rows": 1005,
             "distinct_observation_days": 520, "parameter_count": 5,
             "parameters": ["discharge", "water_level"],
             "first_observation_date": "2024-03-04", "last_observation_date": "2026-09-07"},
            {"entity_id": "ent_other", "post_code": 14004,
             "station_name": "Иле - второй пост", "water_object_name": "Иле",
             "basin": "Ili-Balkhash Basin", "latitude": 43.9, "longitude": 79.5,
             "observation_count": 998, "total_measurement_rows": 998,
             "distinct_observation_days": 510, "parameter_count": 4,
             "parameters": ["discharge"], "first_observation_date": "2024-03-04",
             "last_observation_date": "2026-09-07"},
        ]}

    def fake_graph(iri, **kwargs):
        graph_calls.append(iri)
        return {"row_count": 2, "rows": [
            {"subject": iri, "predicate": "https://aiforenergy.kz/ontology/locatedOn",
             "object": "https://aiforenergy.kz/id/entity/ent_ili"},
        ]}

    monkeypatch.setattr(pipeline, "run_readonly_sql", fake_sql)
    monkeypatch.setattr(pipeline, "graph_neighborhood", fake_graph)
    result = pipeline._ili_station_ranking_summary(
        "Найди гидропосты на реке Или. Выбери пост с наибольшим количеством "
        "наблюдений за 2024–2026 годы и покажи основную информацию"
    )
    assert result["decision_state"] == "ANSWER"
    assert result["metadata"]["llm_usage"] == "none_deterministic_path"
    assert "1005" in result["report"]
    assert "Иле - аул Жидели" in result["report"]
    assert graph_calls == [f"https://aiforenergy.kz/id/entity/{station_id}"]
    assert len(sql_calls) == 1
    statuses = {
        item["evidence_type"]: item["status"]
        for item in result["evidence"]["adaptive_evidence"]["coverage"]["requirements"]
    }
    assert statuses == {key: "SATISFIED" for key in (
        "RIVER_ENTITY", "STATION_MEMBERSHIP", "OBSERVATION_COUNTS",
        "TEMPORAL_FILTER", "STATION_METADATA", "PROVENANCE",
    )}
    assert "ent_452" not in result["report"]
    assert result["demand"]["semantic_intents"] == [
        "STATION_DISCOVERY", "TEMPORAL_COVERAGE", "RANKING", "ENTITY_SUMMARY",
    ]


def test_hpp_hydrology_gap_summary_uses_closure_bridge_generation_and_association(monkeypatch):
    def fake_sql(sql, *, limit):
        if "FROM vw_hpp_hydrology_closure" in sql:
            row = {"hpp_count": 36, "hpp_with_station_links": 3,
                   "related_station_links": 15, "hpp_with_2024_plus_hydrology": 3,
                   "hpp_with_quarterly_generation_2024_plus": 22,
                   "hpp_with_annual_generation_2024_plus": 29,
                   "hydrology_start": "2024-03-04", "hydrology_end": "2026-09-07"}
        elif "FROM bridge_hpp_hydrology_station" in sql:
            row = {"bridge_row_count": 15, "linked_hpp_count": 3,
                   "linked_station_count": 8, "linked_river_count": 2}
        elif "FROM vw_hydropower_generation_registry" in sql:
            row = {"generation_row_count": 172, "generation_hpp_count": 22,
                   "first_year": 2024, "last_year": 2026,
                   "generation_rows_2024_plus": 172, "rows_with_source_backed_unit": 0}
        elif "FROM vw_hpp_hydrology_daily" in sql:
            row = {"hydrology_row_count": 10354, "hydrology_hpp_count": 3,
                   "hydrology_station_count": 8, "hydrology_river_count": 2,
                   "hydrology_parameter_count": 5, "hydrology_start": "2024-03-04",
                   "hydrology_end": "2026-09-07"}
        elif "FROM vw_hpp_hydrology_quarterly_features" in sql:
            row = {"feature_row_count": 60, "exact_lag_row_count": 40}
        elif "FROM vw_hpp_hydrology_quarterly_association" in sql:
            row = {"association_row_count": 50, "valid_association_count": 0,
                   "maximum_paired_quarters": 0}
        elif "FROM vw_hpp_hydrology_quarterly" in sql:
            row = {"quarterly_row_count": 60, "quarterly_hpp_count": 3,
                   "valid_paired_quarter_rows": 0, "overlap_start": None,
                   "overlap_end": None}
        else:
            raise AssertionError(sql)
        return {"row_count": 1, "rows": [row]}

    monkeypatch.setattr(pipeline, "run_readonly_sql", fake_sql)
    result = pipeline._hpp_hydrology_gap_summary(
        "На основе нынешних данных приведи, чего не хватает для полноты картины связи "
        "между ГЭС и гидрологией, сколько воды тратит ГЭС на выработку и где пробелы"
    )
    assert result["decision_state"] == "PARTIAL"
    assert result["metadata"]["llm_usage"] == "none_deterministic_path"
    assert "36" in result["report"]
    assert "15" in result["report"]
    assert "172" in result["report"]
    assert "76 ГЭС" not in result["report"]
    assert "нет доказанной связи с гидропостом" in result["report"]
    assert len(result["evidence"]["dwh"]["sql_results"]) == 7


def test_hpp_hydrology_gap_query_does_not_require_generation_words(monkeypatch):
    calls = []

    def fake_sql(sql, *, limit):
        calls.append(sql)
        if "FROM vw_hpp_hydrology_closure" in sql:
            row = {"hpp_count": 36, "hpp_with_station_links": 3,
                   "related_station_links": 15, "hpp_with_2024_plus_hydrology": 3,
                   "hpp_with_quarterly_generation_2024_plus": 22,
                   "hpp_with_annual_generation_2024_plus": 29,
                   "hydrology_start": "2024-03-04", "hydrology_end": "2026-09-07"}
        elif "FROM bridge_hpp_hydrology_station" in sql:
            row = {"bridge_row_count": 15, "linked_hpp_count": 3,
                   "linked_station_count": 8, "linked_river_count": 2}
        elif "FROM vw_hydropower_generation_registry" in sql:
            row = {"generation_row_count": 172, "generation_hpp_count": 22,
                   "first_year": 2024, "last_year": 2026,
                   "generation_rows_2024_plus": 172, "rows_with_source_backed_unit": 0}
        elif "FROM vw_hpp_hydrology_daily" in sql:
            row = {"hydrology_row_count": 10354, "hydrology_hpp_count": 3,
                   "hydrology_station_count": 8, "hydrology_river_count": 2,
                   "hydrology_parameter_count": 5, "hydrology_start": "2024-03-04",
                   "hydrology_end": "2026-09-07"}
        elif "FROM vw_hpp_hydrology_quarterly_features" in sql:
            row = {"feature_row_count": 60, "exact_lag_row_count": 40}
        elif "FROM vw_hpp_hydrology_quarterly_association" in sql:
            row = {"association_row_count": 50, "valid_association_count": 0,
                   "maximum_paired_quarters": 0}
        elif "FROM vw_hpp_hydrology_quarterly" in sql:
            row = {"quarterly_row_count": 60, "quarterly_hpp_count": 3,
                   "valid_paired_quarter_rows": 0, "overlap_start": None, "overlap_end": None}
        else:
            raise AssertionError(sql)
        return {"row_count": 1, "rows": [row]}

    monkeypatch.setattr(pipeline, "run_readonly_sql", fake_sql)
    result = pipeline._hpp_hydrology_gap_summary(
        "На основе нынешних данных приведи, чего не хватает для полноты картины связи между ГЭС и гидрологией."
    )
    assert result is not None
    assert result["demand"]["intent"] == "EVIDENCE_GAP_ANALYSIS"
    assert "Квартальные generation-факты" in result["report"]
    assert "76 ГЭС" not in result["report"]
    assert len(calls) == 7


def test_hpp_relationship_and_impact_use_parameter_scoped_diagnostics(monkeypatch):
    def fake_sql(sql, *, limit):
        if "FROM bridge_hpp_hydrology_station" in sql:
            row = {"bridge_row_count": 15, "linked_hpp_count": 3,
                   "linked_station_count": 8, "linked_river_count": 2}
        elif "WITH role_daily AS" in sql:
            row = {"comparable_date_count": 0, "comparable_hpp_count": 0,
                   "upstream_mean": None, "downstream_mean": None, "mean_difference": None}
        elif "FROM vw_hpp_hydrology_daily" in sql:
            assert "parameter_name =" in sql
            row = {"observation_count": 2089, "hpp_count": 3, "station_count": 5,
                   "period_start": "2024-03-04", "period_end": "2026-09-07"}
        elif "FROM vw_hpp_hydrology_quarterly_association" in sql:
            row = {"diagnostic_row_count": 10, "valid_association_count": 0,
                   "maximum_paired_quarters": 0}
        elif "FROM vw_hpp_hydrology_quarterly" in sql:
            row = {"valid_paired_quarter_rows": 0, "paired_hpp_count": 0,
                   "overlap_start": None, "overlap_end": None}
        else:
            raise AssertionError(sql)
        return {"row_count": 1, "rows": [row]}

    monkeypatch.setattr(pipeline, "run_readonly_sql", fake_sql)
    impact = pipeline._hpp_hydrology_relationship_summary("Каков импакт ГЭС на расход воды?")
    relationship = pipeline._hpp_hydrology_relationship_summary("Есть ли связь между ГЭС и уровнем воды?")
    assert impact["decision_state"] == "PARTIAL"
    assert impact["demand"]["intent"] == "IMPACT_ANALYSIS"
    assert "не установлен" in impact["report"]
    assert relationship["demand"]["intent"] == "RELATIONSHIP"
    assert "Статистическая связь не установлена" in relationship["report"]
    assert "причинность установлена" not in relationship["report"]
