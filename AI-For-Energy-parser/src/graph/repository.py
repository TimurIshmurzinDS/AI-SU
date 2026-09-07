from __future__ import annotations

from src.graph.config import (
    GraphDBConfig,
)


def repository_config_ttl(
    config: GraphDBConfig,
) -> str:
    repository_id = (
        config.repository_id
    )

    if not repository_id.replace(
        "-",
        "",
    ).replace(
        "_",
        "",
    ).isalnum():
        raise ValueError(
            "GraphDB repository ID may contain only "
            "letters, digits, '-' and '_'."
        )

    return f"""@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix rep: <http://www.openrdf.org/config/repository#> .
@prefix sr: <http://www.openrdf.org/config/repository/sail#> .
@prefix sail: <http://www.openrdf.org/config/sail#> .
@prefix graphdb: <http://www.ontotext.com/config/graphdb#> .

[] a rep:Repository ;
    rep:repositoryID "{repository_id}" ;
    rdfs:label "AI for Energy Hydro Knowledge Graph" ;
    rep:repositoryImpl [
        rep:repositoryType "graphdb:SailRepository" ;
        sr:sailImpl [
            sail:sailType "graphdb:Sail" ;
            graphdb:ruleset "empty" ;
            graphdb:enable-context-index "true" ;
            graphdb:enablePredicateList "true" ;
            graphdb:enable-literal-index "true" ;
            graphdb:in-memory-literal-properties "true"
        ]
    ] .
"""
