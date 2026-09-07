import json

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


# 1. Sample
sampler = TableSampler(max_rows=12)

sample = sampler.sample(
    table,
    filename="demo_hydropower_history.xlsx",
)


# 2. LLM semantic understanding
profiler = SemanticProfiler()

profile = profiler.profile(sample)


# 3. Deterministic temporal refinement
temporal_analyzer = TemporalPatternAnalyzer()

refined_profile = temporal_analyzer.refine(
    table=table,
    profile=profile,
)


# 4. Deterministic knowledge construction
builder = KnowledgeBuilder()

batch = builder.build(
    table=table,
    profile=refined_profile,
    filename="demo_hydropower_history.xlsx",
)


print()
print("=" * 80)
print("REFINED SEMANTIC PROFILE")
print("=" * 80)

print(
    json.dumps(
        refined_profile.model_dump(
            mode="json"
        ),
        ensure_ascii=False,
        indent=2,
    )
)


print()
print("=" * 80)
print("KNOWLEDGE BATCH")
print("=" * 80)

print(
    json.dumps(
        batch.model_dump(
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
    f"Entities:  {len(batch.entities)}"
)

print(
    f"Facts:     {len(batch.facts)}"
)

print(
    f"Relations: {len(batch.relations)}"
)

print(
    f"Warnings:  {len(batch.warnings)}"
)
