from types import SimpleNamespace

from src.sources.automatic.web_harvester import (
    WebSourceHarvester,
)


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

    selected = (
        WebSourceHarvester
        .select_resources(
            resources,
            resource_kinds={
                "file"
            },
            limit=2,
        )
    )

    assert [
        item.url
        for item
        in selected
    ] == [
        "https://example.org/3",
        "https://example.org/4",
    ]
