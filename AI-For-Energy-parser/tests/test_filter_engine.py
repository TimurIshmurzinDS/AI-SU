import pandas as pd
from src.processing.filter_engine import FilterEngine
from src.processing.models import FilterRule


def test_equals_case_insensitive():
    df = pd.DataFrame({
        "country": ["Kazakhstan", "KAZAKHSTAN", "Kyrgyzstan"],
        "value": [1, 2, 3],
    })

    result = FilterEngine().apply(
        df,
        [
            FilterRule(
                column="country",
                operator="equals",
                value="kazakhstan",
            )
        ],
    )

    assert len(result) == 2
    assert result["value"].tolist() == [1, 2]


def test_in_filter():
    df = pd.DataFrame({
        "region": ["Almaty", "Zhambyl", "Karaganda", "Astana"]
    })

    result = FilterEngine().apply(
        df,
        [
            FilterRule(
                column="region",
                operator="in",
                value=["Almaty", "Zhambyl", "Karaganda"],
            )
        ],
    )

    assert len(result) == 3
