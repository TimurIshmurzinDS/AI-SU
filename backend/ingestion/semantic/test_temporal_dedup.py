import json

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
            "Мощность, МВт": 364,
            "Количество турбин": 4,
            "Дата": "2025-01-01",
        },
        {
            "Станция": "Капчагайская ГЭС",
            "Река": "Или",
            "Мощность, МВт": 400,
            "Количество турбин": 4,
            "Дата": "2026-01-01",
        },
        {
            "Станция": "Шульбинская ГЭС",
            "Река": "Иртыш",
            "Мощность, МВт": 702,
            "Количество турбин": 6,
            "Дата": "2026-01-01",
        },
    ],
)


# ============================================================
# 1. Semantic sample
# ============================================================

sample = TableSampler(
    max_rows=12
).sample(
    table,
    filename=(
        "demo_hydropower_history.xlsx"
    ),
)


# ============================================================
# 2. LLM semantic understanding
# ============================================================

profile = SemanticProfiler().profile(
    sample
)


# ============================================================
# 3. Full-table temporal refinement
# ============================================================

refined = (
    TemporalPatternAnalyzer()
    .refine(
        table=table,
        profile=profile,
    )
)


# ============================================================
# 4. Build row-level knowledge
# ============================================================

raw_batch = KnowledgeBuilder().build(
    table=table,
    profile=refined,
    filename=(
        "demo_hydropower_history.xlsx"
    ),
)


# ============================================================
# 5. Canonicalize inside current ingestion job
# ============================================================

canonical_batch = (
    CandidateDeduplicator()
    .deduplicate(
        raw_batch
    )
)


# ============================================================
# Results
# ============================================================

capacity_profile = next(
    item
    for item in refined.columns
    if item.concept == "installedCapacity"
)


turbine_profile = next(
    item
    for item in refined.columns
    if item.concept == "turbineCount"
)


print()
print("=" * 80)
print("TEMPORAL SEMANTICS")
print("=" * 80)

print(
    json.dumps(
        {
            "installedCapacity": (
                capacity_profile.model_dump(
                    mode="json"
                )
            ),
            "turbineCount": (
                turbine_profile.model_dump(
                    mode="json"
                )
            ),
        },
        ensure_ascii=False,
        indent=2,
    )
)


print()
print("=" * 80)
print("BEFORE DEDUP")
print("=" * 80)

print(
    f"Entities:  "
    f"{len(raw_batch.entities)}"
)

print(
    f"Facts:     "
    f"{len(raw_batch.facts)}"
)

print(
    f"Relations: "
    f"{len(raw_batch.relations)}"
)


print()
print("=" * 80)
print("AFTER DEDUP")
print("=" * 80)

print(
    f"Entities:  "
    f"{len(canonical_batch.entities)}"
)

print(
    f"Facts:     "
    f"{len(canonical_batch.facts)}"
)

print(
    f"Relations: "
    f"{len(canonical_batch.relations)}"
)


print()
print("=" * 80)
print("CANONICAL ENTITIES")
print("=" * 80)

for entity in canonical_batch.entities:
    print(
        entity.entity_type,
        "->",
        entity.label,
        "->",
        entity.temp_id,
        "rows=",
        entity.metadata.get(
            "source_rows"
        ),
    )


print()
print("=" * 80)
print("FACTS")
print("=" * 80)

for fact in canonical_batch.facts:
    print(
        fact.subject_temp_id,
        "|",
        fact.concept,
        "=",
        fact.value,
        fact.unit or "",
        "|",
        fact.knowledge_kind.value,
        "|",
        fact.observed_at,
    )


print()
print("=" * 80)
print("RELATIONS")
print("=" * 80)

for relation in canonical_batch.relations:
    print(
        relation.subject_temp_id,
        "|",
        relation.predicate,
        "|",
        relation.object_temp_id,
    )
