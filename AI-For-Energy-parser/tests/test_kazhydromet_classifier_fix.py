from src.domain.kazhydromet.extractor import (
    is_hydrology_table,
    is_reservoir_table,
)
from src.extraction.models import (
    ExtractedTable,
    ExtractedValue,
)


def row(values):
    return [
        ExtractedValue(
            raw_value=value
        )
        for value
        in values
    ]


def test_hydrology_table_is_not_reservoir():
    hydrology = ExtractedTable(
        columns=[
            "Название гидрологического поста",
            "Критический уровень воды, см",
            "Уровень воды, см",
            "Изменение уровня воды за сутки, ±см",
            "Расход воды, м3/сек",
            "Состояние водного объекта",
        ],
        rows=[
            row([
                "р.Шу-с.Белбасар",
                546,
                204,
                0,
                17.7,
                "-",
            ]),
            row([
                "р.Талас-с.Жасоркен",
                345,
                117,
                0,
                22.5,
                "-",
            ]),
        ],
    )

    assert (
        is_hydrology_table(
            hydrology
        )
        is True
    )

    assert (
        is_reservoir_table(
            hydrology
        )
        is False
    )
