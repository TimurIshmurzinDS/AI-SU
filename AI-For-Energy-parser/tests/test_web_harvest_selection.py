from datetime import date
from types import SimpleNamespace

from src.sources.automatic.web_harvester import (
    WebSourceHarvester,
)
from src.sources.models import DiscoveredResource


def _resource(
    kind: str,
    index: int,
):
    return SimpleNamespace(
        metadata={
            "resource_kind":
            kind,
        },
        url=(
            f"https://example.org/{index}"
        ),
    )


def test_kind_filter_is_applied_before_limit():
    resources = [
        _resource(
            "image",
            1,
        ),
        _resource(
            "image",
            2,
        ),
        _resource(
            "file",
            3,
        ),
        _resource(
            "file",
            4,
        ),
        _resource(
            "file",
            5,
        ),
    ]

    selected = WebSourceHarvester.select_resources(
        resources,
        resource_kinds={"file"},
        limit=2,
    )

    assert [item.url for item in selected] == [
        "https://example.org/3",
        "https://example.org/4",
    ]


def test_explicit_old_year_is_filtered_before_web_download():
    resources = [
        DiscoveredResource(
            url="https://example.org/report-2023.pdf",
            label="Annual report 2023",
        ),
        DiscoveredResource(
            url="https://example.org/report-2026.pdf",
            label="Annual report 2026",
        ),
        DiscoveredResource(
            url="https://example.org/current",
            label="Current system page",
        ),
    ]

    selected = WebSourceHarvester.select_resources(
        resources,
        resource_kinds=None,
        limit=10,
        start_date=date(2024, 1, 1),
        end_date=date(2026, 9, 7),
    )

    assert [item.label for item in selected] == [
        "Annual report 2026",
        "Current system page",
    ]
