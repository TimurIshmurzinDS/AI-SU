from datetime import date

from sqlalchemy import create_engine, text

from backend.analytics import service
from backend.analytics import map_service


def test_hydropost_observations_reads_bounded_postgres_series(monkeypatch):
    class FixedDate:
        def __new__(cls, *args):
            return date(*args)

        @staticmethod
        def today():
            return date(2026, 9, 7)

    database = create_engine("sqlite+pysqlite:///:memory:", future=True)
    with database.begin() as connection:
        connection.execute(text("CREATE TABLE dim_entity (entity_id TEXT, canonical_name TEXT, entity_type TEXT)"))
        connection.execute(text("CREATE TABLE dim_parameter (parameter_id TEXT, parameter_name TEXT, canonical_unit TEXT)"))
        connection.execute(text("""
            CREATE TABLE fact_observation (
                entity_id TEXT, parameter_id TEXT, observation_date DATE,
                value_numeric REAL, value_text TEXT, unit TEXT
            )
        """))
        connection.execute(
            text("INSERT INTO dim_entity VALUES ('ent_station', 'Иле — пост', 'hydrological_station')")
        )
        connection.execute(
            text("INSERT INTO dim_parameter VALUES ('water_level', 'water_level', 'cm')")
        )
        connection.execute(text("""
            INSERT INTO fact_observation VALUES
              ('ent_station', 'water_level', '2023-12-31', 99, NULL, 'cm'),
              ('ent_station', 'water_level', '2024-01-01', 101, NULL, 'cm'),
              ('ent_station', 'water_level', '2026-09-07', 148, NULL, 'cm')
        """))
    monkeypatch.setattr(service, "engine", lambda: database)
    monkeypatch.setattr(service, "date", FixedDate)

    result = service.hydropost_observations(
        "https://aiforenergy.kz/id/entity/ent_station",
        limit=10,
    )

    assert result["window_start"] == date(2024, 1, 1)
    assert result["window_end"] == date(2026, 9, 7)
    assert result["total"] == 2
    assert [row["value_numeric"] for row in result["observations"]] == [148, 101]


def test_graph_explorer_query_includes_observation_summaries(monkeypatch):
    queries: list[str] = []
    monkeypatch.setattr(service, "graph_summary", lambda: {"available": True})

    def fake_sparql(query: str):
        queries.append(query)
        return []

    monkeypatch.setattr(service, "sparql", fake_sparql)
    result = service.graph_explorer()

    assert result["nodes"] == []
    assert result["edges"] == []
    assert all("ObservationSummary" not in query for query in queries)


def test_energy_network_links_require_asserted_predicate_and_both_coordinates(monkeypatch):
    queries: list[str] = []

    def fake_sparql(query: str):
        queries.append(query)
        return [{
            "source": "https://example.test/hpp",
            "target": "https://example.test/substation",
            "predicate": "https://aiforenergy.kz/ontology/feeds",
            "sourceLabel": "HPP",
            "targetLabel": "Substation",
            "sourceLat": "43.5",
            "sourceLon": "77.1",
            "targetLat": "43.7",
            "targetLon": "77.4",
        }]

    monkeypatch.setattr(map_service, "service_sparql", fake_sparql)
    links = map_service.graph_network_links()

    assert len(links) == 1
    assert links[0]["predicate"] == "feeds"
    assert links[0]["source_lon"] == 77.1
    assert links[0]["geometry_semantics"] == "SEMANTIC_RELATION"
    assert links[0]["not_physical_infrastructure"] is True
    assert "VALUES ?predicate { ae:feeds ae:connectedTo ae:locatedOn ae:usesReservoir }" in queries[0]
    assert "rdf:type ae:HydropowerPlant" in queries[0]
