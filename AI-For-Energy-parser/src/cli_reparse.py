from rich.console import Console
from rich.table import Table

from src.core.enums import IngestionStatus
from src.extraction.store import ExtractedStore
from src.ingestion.raw_store import RawStore
from src.ingestion.service import IngestionService
from src.storage.catalog import AssetCatalog


console = Console()


def reparse_asset(
    asset_id: str,
):
    catalog = AssetCatalog()
    ingestion = IngestionService()

    asset = catalog.find_asset(
        asset_id
    )

    if not asset.stored_path:
        raise ValueError(
            f"Asset {asset_id} has no stored_path."
        )

    document, inspection, extracted_path = (
        ingestion.parse_asset(
            asset
        )
    )

    profile, profile_path = (
        ingestion.profile_document(
            document
        )
    )

    validation = (
        ingestion.validator.validate(
            document
        )
    )

    asset.status = (
        IngestionStatus.PROFILED
    )

    asset.metadata[
        "profile_path"
    ] = str(
        profile_path.resolve()
    )

    asset.metadata[
        "schema_fingerprint"
    ] = (
        profile.schema_fingerprint
    )

    asset.metadata[
        "extraction_valid"
    ] = validation.valid

    asset.metadata[
        "validation_issues"
    ] = [
        issue.model_dump()
        for issue
        in validation.issues
    ]

    ingestion.raw_store.write_manifest(
        asset
    )

    table = Table(
        title="Reparse result"
    )

    table.add_column(
        "Property"
    )

    table.add_column(
        "Value"
    )

    values = {
        "asset_id":
        asset.asset_id,

        "parser":
        document.parser_name,

        "text_blocks":
        len(
            document.text_blocks
        ),

        "tables":
        len(
            document.tables
        ),

        "native_tables":
        document.metadata.get(
            "native_tables_total"
        ),

        "fallback_tables":
        document.metadata.get(
            "fallback_tables_total"
        ),

        "layout_available":
        document.metadata.get(
            "layout_available"
        ),

        "warnings":
        [
            warning.code
            for warning
            in document.warnings
        ],

        "extracted_path":
        extracted_path,
    }

    for key, value in (
        values.items()
    ):
        table.add_row(
            str(key),
            str(value),
        )

    console.print(table)


def reparse_source(
    source_name: str,
):
    catalog = AssetCatalog()

    assets = (
        catalog.find_by_source(
            source_name
        )
    )

    for asset in assets:
        console.print(
            f"\n[bold]{asset.asset_id}"
            f"[/bold]"
        )

        reparse_asset(
            asset.asset_id
        )
