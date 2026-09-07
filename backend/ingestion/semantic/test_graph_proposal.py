import json

from backend.core.config import settings

from backend.graph.client import GraphDBClient
from backend.graph.reader import GraphReader
from backend.graph.resolver import GraphEntityResolver
from backend.graph.rdf_mapper import RDFMapper

from backend.ingestion.schemas import TableData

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
            "Станция": "Капчагайская ГЭС",
            "Река": "Или",
            "Мощность, МВт": 364,
            "Количество турбин": 4,
            "Дата": "2024-01-01",
        },
        {
            "Станция": "Капчагайская ГЭС",
            "Река": "Или",
            "Мощность, МВт": 400,
            "Количество турбин": 4,
            "Дата": "2026-01-01",
        },
    ],
)


sample = TableSampler().sample(
    table,
    filename="demo_graph_proposal.xlsx",
)


profile = SemanticProfiler().profile(
    sample
)


refined = TemporalPatternAnalyzer().refine(
    table=table,
    profile=profile,
)


raw_batch = KnowledgeBuilder().build(
    table=table,
    profile=refined,
    filename="demo_graph_proposal.xlsx",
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
    GraphReader(client)
)


resolved = GraphResolutionBridge(
    resolver=resolver,
    rdf_mapper=RDFMapper(),
).resolve(
    canonical_batch
)


proposal = GraphChangeProposalBuilder().build(
    resolved
)


print()
print("=" * 80)
print("ENTITIES")
print("=" * 80)

for entity in resolved.entities:
    print(
        entity.label,
        "->",
        entity.uri,
        "| existing=",
        entity.existing,
    )


print()
print("=" * 80)
print("GRAPH CHANGE PROPOSAL")
print("=" * 80)

print(
    json.dumps(
        proposal.model_dump(
            mode="json"
        ),
        ensure_ascii=False,
        indent=2,
    )
)


print()
print("=" * 80)
print("SUMMARY")
print("=" * 80)

print(
    "New resources:",
    len(proposal.new_entities),
)

print(
    "Existing resources:",
    len(proposal.existing_entities),
)

print(
    "Triples:",
    len(proposal.triples),
)

print(
    "Warnings:",
    len(proposal.warnings),
)
