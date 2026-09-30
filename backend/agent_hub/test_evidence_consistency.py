from backend.agent_hub.evidence_consistency import EvidenceConsistencyValidator


def test_query_failure_is_not_reported_as_absent_domain_data():
    result = EvidenceConsistencyValidator().validate({
        "dwh": {"sql_results": [], "sql_failures": [{"name": "stations", "error": "timeout"}]},
        "graph": {"search_results": [{"result": {"row_count": 76}}]},
    })
    assert result["retrieval_status"] == "QUERY_FAILED"
    domain = next(item for item in result["checks"] if item["check"] == "DOMAIN_COUNTS")
    assert domain["graph_search_rows_are_domain_count"] is False


def test_null_or_undercovered_association_is_diagnostic_only():
    result = EvidenceConsistencyValidator().validate({
        "dwh": {"sql_results": [{
            "name": "hpp_hydrology_association",
            "result": {"rows": [
                {"paired_quarter_count": 0, "pearson_correlation": None},
                {"paired_quarter_count": 3, "pearson_correlation": 0.9},
            ]},
        }], "sql_failures": []},
    })
    association = next(item for item in result["checks"] if item["check"] == "STATISTICAL_ASSOCIATION")
    assert association["diagnostic_rows"] == 2
    assert association["valid_association_rows"] == 0
    assert association["available"] is False


def test_retrieved_generation_is_distinct_from_not_retrieved():
    result = EvidenceConsistencyValidator().validate({
        "dwh": {"sql_results": [{
            "name": "generation_coverage",
            "result": {"rows": [{"generation_value": 12.0}, {"generation_value": 13.0}]},
        }], "sql_failures": []},
    })
    generation = next(item for item in result["checks"] if item["check"] == "GENERATION_AVAILABILITY")
    assert generation["retrieved_rows"] == 2
    assert generation["claim_rule"] == "NOT_RETRIEVED is distinct from NOT_IN_PLATFORM"
