import json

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
# Semantic pipeline
# ============================================================

sample = TableSampler().sample(
    table,
    filename=(
        "demo_graph_resolution.xlsx"
    ),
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
        filename=(
            "demo_graph_resolution.xlsx"
        ),
    )
)


canonical_batch = (
    CandidateDeduplicator()
    .deduplicate(
        raw_batch
    )
)


# ============================================================
# REAL GraphDB
# ============================================================

client = GraphDBClient(
    base_url=settings.graphdb_url,
    repository=settings.graphdb_repository,
)


reader = GraphReader(
    client
)


resolver = GraphEntityResolver(
    reader
)


bridge = GraphResolutionBridge(
    resolver=resolver,
    rdf_mapper=RDFMapper(),
)


resolved = bridge.resolve(
    canonical_batch
)


# ============================================================
# Output
# ============================================================

print()
print("=" * 80)
print("GRAPHDB CONFIG")
print("=" * 80)

print(
    "URL:",
    settings.graphdb_url,
)

print(
    "Repository:",
    settings.graphdb_repository,
)


print()
print("=" * 80)
print("RESOLVED ENTITIES")
print("=" * 80)

for entity in resolved.entities:

    print(
        entity.entity_type,
        "|",
        entity.label,
        "| existing=",
        entity.existing,
        "| method=",
        entity.resolver_method,
        "| score=",
        entity.resolver_score,
    )

    print(
        "  URI:",
        entity.uri,
    )

    print(
        "  CLASS:",
        entity.class_uri,
    )


print()
print("=" * 80)
print("RESOLVED FACTS")
print("=" * 80)

for fact in resolved.facts:

    print(
        fact.subject_uri,
        "|",
        fact.predicate,
        "|",
        fact.predicate_uri,
        "|",
        fact.value,
        fact.unit or "",
        "|",
        fact.knowledge_kind.value,
        "|",
        fact.observed_at,
    )


print()
print("=" * 80)
print("RESOLVED RELATIONS")
print("=" * 80)

for relation in resolved.relations:

    print(
        relation.subject_uri,
        "|",
        relation.predicate_uri,
        "|",
        relation.object_uri,
    )


print()
print("=" * 80)
print("WARNINGS")
print("=" * 80)

print(
    json.dumps(
        resolved.warnings,
        ensure_ascii=False,
        indent=2,
    )
)
