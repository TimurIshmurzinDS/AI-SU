from __future__ import annotations

import uuid

from backend.core.config import settings

from backend.graph.client import (
    GraphDBClient,
)

from backend.graph.reader import (
    GraphReader,
)

from backend.graph.resolver import (
    GraphEntityResolver,
)

from backend.graph.rdf_mapper import (
    RDFMapper,
)

from backend.graph.writer import (
    GraphWriter,
)

from backend.ingestion.schemas import (
    TableData,
)

from backend.ingestion.semantic.table_sampler import (
    TableSampler,
)

from backend.ingestion.semantic.temporal_analyzer import (
    TemporalPatternAnalyzer,
)

from backend.ingestion.semantic.knowledge_builder import (
    KnowledgeBuilder,
)

from backend.ingestion.semantic.candidate_deduplicator import (
    CandidateDeduplicator,
)

from backend.ingestion.semantic.graph_resolution_bridge import (
    GraphResolutionBridge,
)

from backend.ingestion.semantic.graph_proposal_builder import (
    GraphChangeProposalBuilder,
)

from backend.agents.llm_agents.ingestion_agent.semantic_profiler import (
    SemanticProfiler,
)


# ============================================================
# Demo source
# ============================================================

table = TableData(
    name="HydropowerHistory",
    columns=[
        "Станция",
        "Река",
        "Мощность, МВт",
        "Количество турбин",
        "Дата",
    ],
    rows=[
        {
            "Станция":
                "Капчагайская ГЭС",

            "Река":
                "Или",

            "Мощность, МВт":
                364,

            "Количество турбин":
                4,

            "Дата":
                "2024-01-01",
        },
        {
            "Станция":
                "Капчагайская ГЭС",

            "Река":
                "Или",

            "Мощность, МВт":
                400,

            "Количество турбин":
                4,

            "Дата":
                "2026-01-01",
        },
    ],
)


# ============================================================
# Build proposal
# ============================================================

sample = TableSampler().sample(
    table,
    filename="demo_commit.xlsx",
)


profile = (
    SemanticProfiler()
    .profile(
        sample
    )
)


refined = (
    TemporalPatternAnalyzer()
    .refine(
        table=table,
        profile=profile,
    )
)


raw_batch = (
    KnowledgeBuilder()
    .build(
        table=table,
        profile=refined,
        filename="demo_commit.xlsx",
    )
)


canonical_batch = (
    CandidateDeduplicator()
    .deduplicate(
        raw_batch
    )
)


client = GraphDBClient(
    base_url=settings.graphdb_url,
    repository=settings.graphdb_repository,
)


resolver = GraphEntityResolver(
    GraphReader(
        client
    )
)


resolved = (
    GraphResolutionBridge(
        resolver=resolver,
        rdf_mapper=RDFMapper(),
    )
    .resolve(
        canonical_batch
    )
)


proposal = (
    GraphChangeProposalBuilder()
    .build(
        resolved
    )
)


# ============================================================
# Safe temporary named graph
# ============================================================

job_id = str(
    uuid.uuid4()
)

graph_uri = (
    "http://ai-energy.kz/"
    f"graph/test/{job_id}"
)


writer = GraphWriter(
    client
)


# ============================================================
# DRY RUN
# ============================================================

print()
print("=" * 80)
print("DRY RUN")
print("=" * 80)

print(
    "Graph:",
    graph_uri,
)

sparql = writer.preview_proposal(
    proposal=proposal,
    graph_uri=graph_uri,
)

print()
print(sparql)


# ============================================================
# Ensure clean state
# ============================================================

if writer.graph_exists(
    graph_uri
):
    writer.rollback_graph(
        graph_uri
    )


# ============================================================
# COMMIT
# ============================================================

print()
print("=" * 80)
print("COMMIT")
print("=" * 80)

writer.commit_proposal(
    proposal=proposal,
    graph_uri=graph_uri,
)

print(
    "Graph written."
)


# ============================================================
# VERIFY
# ============================================================

print()
print("=" * 80)
print("VERIFY")
print("=" * 80)

exists = writer.graph_exists(
    graph_uri
)

count = writer.count_graph_triples(
    graph_uri
)

print(
    "Graph exists:",
    exists,
)

print(
    "Triple count:",
    count,
)

expected_count = len(
    proposal.triples
)

print(
    "Expected count:",
    expected_count,
)

if not exists:
    raise RuntimeError(
        "Named graph was not created."
    )

if count != expected_count:
    raise RuntimeError(
        "Triple count mismatch: "
        f"expected {expected_count}, "
        f"got {count}"
    )


# Verify relation to existing IleRiver
relation_ask = f"""
ASK {{
    GRAPH <{graph_uri}> {{
        ?hpp
            <http://ai-energy.kz/ontology/locatedOnRiver>
            <http://smart-water.org/data/IleRiver> .
    }}
}}
"""

relation_ok = client.ask(
    relation_ask
)

print(
    "IleRiver relation:",
    relation_ok,
)

if not relation_ok:
    raise RuntimeError(
        "locatedOnRiver -> IleRiver "
        "relation not found."
    )


# Verify temporal states
state_query = f"""
SELECT
    ?state
    ?value
    ?date
WHERE {{
    GRAPH <{graph_uri}> {{
        ?state
            a
            <http://ai-energy.kz/ontology/TemporalState> ;

            <http://ai-energy.kz/ontology/stateProperty>
            <http://ai-energy.kz/ontology/installedCapacity> ;

            <http://ai-energy.kz/ontology/stateValue>
            ?value ;

            <http://ai-energy.kz/ontology/validAt>
            ?date .
    }}
}}
ORDER BY ?date
"""


states = client.query(
    state_query
)

print(
    "Temporal states:",
    len(states),
)

for row in states:

    value = (
        row.get(
            "value",
            {},
        ).get(
            "value"
        )
    )

    date = (
        row.get(
            "date",
            {},
        ).get(
            "value"
        )
    )

    print(
        "  ",
        date,
        "->",
        value,
        "MW",
    )


if len(states) != 2:
    raise RuntimeError(
        "Expected 2 temporal states."
    )


# ============================================================
# ROLLBACK
# ============================================================

print()
print("=" * 80)
print("ROLLBACK")
print("=" * 80)

writer.rollback_graph(
    graph_uri
)

exists_after = (
    writer.graph_exists(
        graph_uri
    )
)

print(
    "Graph exists after rollback:",
    exists_after,
)

if exists_after:
    raise RuntimeError(
        "Rollback failed."
    )


print()
print("=" * 80)
print("SUCCESS")
print("=" * 80)

print(
    "Dry-run:   OK"
)

print(
    "Commit:    OK"
)

print(
    "Verify:    OK"
)

print(
    "Rollback:  OK"
)
