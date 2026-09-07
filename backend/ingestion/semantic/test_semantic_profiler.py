import json

from backend.ingestion.schemas import TableData
from backend.ingestion.semantic.table_sampler import (
    TableSampler,
)
from backend.agents.llm_agents.ingestion_agent.semantic_profiler import (
    SemanticProfiler,
)


table = TableData(
    name="Hydropower",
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
            "Дата": "2026-08-18",
        },
        {
            "Станция": "Шульбинская ГЭС",
            "Река": "Иртыш",
            "Мощность, МВт": 702,
            "Количество турбин": 6,
            "Дата": "2026-08-19",
        },
    ],
)


sampler = TableSampler()

sample = sampler.sample(
    table,
    filename="demo_hydropower.xlsx",
)


profiler = SemanticProfiler()

profile = profiler.profile(sample)


print(
    json.dumps(
        profile.model_dump(mode="json"),
        ensure_ascii=False,
        indent=2,
    )
)