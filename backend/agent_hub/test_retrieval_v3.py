from backend.agent_hub.retrieval import (
    validate_readonly_sparql,
    validate_readonly_sql,
    validate_scoped_sql,
)


def test_select_sql_allowed():
    value = validate_readonly_sql(
        "SELECT * FROM fact_observation LIMIT 10"
    )
    assert value.startswith("SELECT")


def test_cte_sql_allowed():
    value = validate_readonly_sql(
        """
        WITH x AS (
            SELECT 1 AS value
        )
        SELECT * FROM x
        """
    )
    assert value.lstrip().upper().startswith("WITH")


def test_scoped_sql_allows_basin_view_and_cte():
    value = validate_scoped_sql(
        "WITH x AS (SELECT * FROM vw_hydro_scope_entities) SELECT * FROM x"
    )
    assert "vw_hydro_scope_entities" in value


def test_scoped_sql_allows_registry_application_views():
    value = validate_scoped_sql(
        "SELECT * FROM vw_hydropower_generation_registry"
    )
    assert "vw_hydropower_generation_registry" in value


def test_scoped_sql_does_not_treat_extract_from_as_a_relation():
    value = validate_scoped_sql(
        "SELECT EXTRACT(YEAR FROM obs.observation_date) AS year "
        "FROM vw_hydropost_observations obs"
    )
    assert "EXTRACT" in value


def test_scoped_sql_rejects_raw_nationwide_table():
    try:
        validate_scoped_sql("SELECT * FROM fact_observation")
    except ValueError as exc:
        assert "Ile-Balkhash" in str(exc)
        return
    raise AssertionError("raw/general datasets must be hidden from Decision/RAG")


def test_write_sql_rejected():
    try:
        validate_readonly_sql(
            "DELETE FROM fact_observation"
        )
    except ValueError:
        return
    raise AssertionError("DELETE must be rejected")


def test_write_cte_rejected():
    try:
        validate_readonly_sql(
            """
            WITH x AS (
                DELETE FROM fact_observation
                RETURNING *
            )
            SELECT * FROM x
            """
        )
    except ValueError:
        return
    raise AssertionError("write CTE must be rejected")


def test_select_sparql_allowed():
    value = validate_readonly_sparql(
        """
        PREFIX ex: <http://example.org/>
        SELECT ?s WHERE {
            ?s ?p ?o .
        }
        """
    )
    assert "SELECT" in value


def test_sparql_update_rejected():
    try:
        validate_readonly_sparql(
            """
            INSERT DATA {
                <http://example.org/a>
                <http://example.org/p>
                <http://example.org/b> .
            }
            """
        )
    except ValueError:
        return
    raise AssertionError("SPARQL INSERT must be rejected")
