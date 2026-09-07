import json

from backend.ingestion.schemas import (
    TableData,
)

from .table_sampler import (
    TableSampler,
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
            "Станция":
                "ГЭС A",

            "Река":
                "Или",

            "Мощность, МВт":
                100,

            "Количество турбин":
                2,

            "Дата":
                "2026-08-18",
        },

        {
            "Станция":
                "ГЭС B",

            "Река":
                "Каратал",

            "Мощность, МВт":
                200,

            "Количество турбин":
                4,

            "Дата":
                "2026-08-19",
        },
    ],
)


sampler = TableSampler()

sample = sampler.sample(
    table,
    filename="demo.xlsx",
)


print(
    json.dumps(
        sample.model_dump(
            mode="json"
        ),
        ensure_ascii=False,
        indent=2,
    )
)
