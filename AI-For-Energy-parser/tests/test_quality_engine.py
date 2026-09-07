import pandas as pd

from src.processing.models import (
    CoordinateRule,
    FreshnessRule,
    ValueMapRule,
)
from src.processing.quality_engine import QualityEngine


def test_region_mapping_case_insensitive():
    df = pd.DataFrame({
        "region": [
            "Almaty Region",
            "almaty oblast",
            "Unknown",
        ]
    })

    result = QualityEngine().apply_value_maps(
        df,
        [
            ValueMapRule(
                column="region",
                output_column="canonical",
                mapping={
                    "Almaty Region": "Almaty",
                    "Almaty oblast": "Almaty",
                },
                case_sensitive=False,
            )
        ],
    )

    assert result["canonical"].tolist() == [
        "Almaty",
        "Almaty",
        "Unknown",
    ]


def test_freshness_rule():
    df = pd.DataFrame({
        "researched": [
            "2025-03-31",
            "2022-08-30",
            None,
        ]
    })

    result = QualityEngine().apply_freshness(
        df,
        [
            FreshnessRule(
                column="researched",
                cutoff_date="2024-01-01",
            )
        ],
    )

    assert result["__freshness_status"].tolist() == [
        "current",
        "stale",
        "unknown",
    ]


def test_coordinates():
    df = pd.DataFrame({
        "lat": [43.9, 120.0, 49.0],
        "lon": [77.0, 77.0, 84.0],
    })

    result = QualityEngine().apply_coordinates(
        df,
        [
            CoordinateRule(
                latitude_column="lat",
                longitude_column="lon",
                project_min_latitude=40.0,
                project_max_latitude=50.0,
                project_min_longitude=65.0,
                project_max_longitude=82.0,
            )
        ],
    )

    assert result["__coordinates_valid"].tolist() == [
        True,
        False,
        True,
    ]

    assert result[
        "__coordinates_in_project_bbox"
    ].tolist() == [
        True,
        False,
        False,
    ]
