from __future__ import annotations

from scripts.publish_cleaned_archives_graph_20261120 import (
    BOUNDARY_SHA256,
    GRAPH_IRI,
    SCOPE_ID,
    build_projection_graph,
    dataset_iri,
    entity_iri,
    term,
)


def test_build_projection_graph_invariants():
    graph, summary = build_projection_graph()
    assert summary["scope_id"] == SCOPE_ID
    assert summary["boundary_sha256"] == BOUNDARY_SHA256
    assert summary["graph_iri"] == GRAPH_IRI
    assert summary["datasets_projected"] == 22
    assert summary["water_temperature_stations"] == 63
    assert summary["measured_discharge_stations"] == 61
    assert summary["ice_snow_stations"] == 28
    assert summary["lake_level_posts"] == 6
    assert summary["whole_waterbodies"] == [
        "ent_4396a0356666577bab41322f0db38c0a",
        "ent_574a2e7e7c6d589ea0162d407a844559",
    ]
    assert summary["persona_meteorological_stations"] == 42
    assert summary["decadal_mapped_meteorological_stations"] == 40
    assert summary["subdaily_meteorological_stations"] == 42
    assert summary["proximity_relations_inferred"] == 0
    assert summary["quarantined_identities_promoted"] == 0
    assert len(graph) > 500

    # Ensure homonymous 'Актогай' stations (4697960 and 4827510) are NOT linked to decadal history
    assert (
        entity_iri("ent_kazhydromet_meteo_4697960"),
        term("hasVerifiedArchiveCoverage"),
        dataset_iri("dm-climat-native-decadal-v1"),
    ) not in graph
    assert (
        entity_iri("ent_kazhydromet_meteo_4827510"),
        term("hasVerifiedArchiveCoverage"),
        dataset_iri("dm-climat-native-decadal-v1"),
    ) not in graph
