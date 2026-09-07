from src.core.enums import (
    AssetFormat,
    SourceOrigin,
)
from src.facts.adapters.registry import (
    SourceFactAdapterRegistry,
)
from src.ingestion.models import (
    SourceAsset,
)


def asset(
    source_name: str | None,
):
    return SourceAsset(
        asset_id="a",
        ingestion_id="i",
        source_origin=(
            SourceOrigin.MANUAL
        ),
        original_filename="x.pdf",
        source_name=source_name,
        detected_format=(
            AssetFormat.PDF
        ),
    )


def test_kazhydromet_adapter_matches():
    adapter = (
        SourceFactAdapterRegistry()
        .match(
            asset(
                "kazhydromet"
            )
        )
    )

    assert adapter is not None
    assert (
        adapter.name
        == "kazhydromet"
    )


def test_unknown_source_uses_no_special_adapter():
    adapter = (
        SourceFactAdapterRegistry()
        .match(
            asset(
                "some_new_portal"
            )
        )
    )

    assert adapter is None
