from src.web_projection.dwh import (
    WebDWHProjector,
)
from src.web_projection.graph import (
    WebGraphProjector,
    WEB_GRAPH,
)


def test_numeric_filter_skips_metadata_fact():
    projector = WebDWHProjector(
        "postgresql://unused"
    )

    facts = [
        {
            "value": 60.0,
            "unit": "percent",
        },
        {
            "value": None,
            "value_text": "2026-03",
            "unit": None,
            "parameter": "dataset_release_date",
        },
    ]

    numeric, skipped = (
        projector.classify(
            facts
        )
    )

    assert len(numeric) == 1
    assert len(skipped) == 1
    assert (
        skipped[0][
            "skip_reason"
        ]
        == "NON_NUMERIC_OR_METADATA_FACT"
    )


def test_period_year_does_not_invent_date():
    projector = WebDWHProjector(
        "postgresql://unused"
    )

    assert (
        projector._observation_date(
            {
                "period_year":
                2024,
            }
        )
        is None
    )


def test_comparator_and_period_preserved_in_metadata():
    projector = WebDWHProjector(
        "postgresql://unused"
    )

    metadata = (
        projector._canonical_metadata(
            {
                "source_name":
                "iha-outlook-2025",

                "source_url":
                "https://example.org",

                "period_year":
                2024,

                "comparator":
                "greater_than",

                "metadata":
                {},
            }
        )
    )

    assert (
        metadata[
            "period_year"
        ]
        == 2024
    )

    assert (
        metadata[
            "temporal_precision"
        ]
        == "year"
    )

    assert (
        metadata[
            "comparator"
        ]
        == "greater_than"
    )


def test_web_graph_has_no_invented_relations():
    graph = WebGraphProjector(
        base_url="http://localhost:7200",
        repository="hydro-kg",
    )

    nt = graph.build_ntriples(
        [
            {
                "entity_id":
                "entity-1",

                "entity_type":
                "hydropower_plant",

                "resolved_name":
                "Example HPP",
            }
        ]
    )

    assert "LOCATED_IN" not in nt
    assert "OPERATED_BY" not in nt
    assert "PART_OF" not in nt
    assert WEB_GRAPH.endswith(
        "/web-semantic"
    )


def test_graph_entity_iri_uses_global_entity_id():
    graph = WebGraphProjector(
        base_url="http://localhost:7200",
        repository="hydro-kg",
    )

    nt = graph.build_ntriples(
        [
            {
                "entity_id":
                "global-id-123",

                "entity_type":
                "region",

                "resolved_name":
                "Europe",
            }
        ]
    )

    assert "global-id-123" in nt
