from collections import Counter

from rich.console import Console
from rich.table import Table

from src.extraction.store import ExtractedStore
from src.storage.catalog import AssetCatalog


console = Console()


def inspect_extracted_asset(
    asset_id: str,
    *,
    text_limit: int = 3000,
):
    catalog = AssetCatalog()
    store = ExtractedStore()

    asset = catalog.find_asset(asset_id)
    document = store.load(asset_id)

    console.print(
        f"\n[bold]Asset:[/bold] {asset.asset_id}"
        f"\n[bold]File:[/bold] {asset.original_filename}"
        f"\n[bold]Source:[/bold] {asset.source_name}"
        f"\n[bold]Date:[/bold] {asset.publication_date}"
        f"\n[bold]Region:[/bold] {asset.region_hint}"
        f"\n[bold]Parser:[/bold] {document.parser_name}\n"
    )

    summary = Table(title="Extraction IR summary")
    summary.add_column("Property")
    summary.add_column("Value")

    values = {
        "text_blocks": len(document.text_blocks),
        "tables": len(document.tables),
        "record_groups": len(document.record_groups),
        "images": len(document.images),
        "linked_assets": len(document.linked_assets),
        "warnings": len(document.warnings),
    }

    for key, value in values.items():
        summary.add_row(str(key), str(value))

    console.print(summary)

    pages = Counter(
        block.locator.page
        for block in document.text_blocks
        if block.locator and block.locator.page is not None
    )

    if pages:
        page_table = Table(title="Text blocks by page")
        page_table.add_column("Page")
        page_table.add_column("Blocks")

        for page, count in sorted(pages.items()):
            page_table.add_row(str(page), str(count))

        console.print(page_table)

    if document.tables:
        table_info = Table(title="Extracted tables")
        table_info.add_column("#")
        table_info.add_column("Name")
        table_info.add_column("Page")
        table_info.add_column("Rows")
        table_info.add_column("Columns")
        table_info.add_column("Headers")

        for idx, extracted in enumerate(document.tables, start=1):
            page = (
                extracted.locator.page
                if extracted.locator
                else None
            )

            table_info.add_row(
                str(idx),
                str(extracted.name or ""),
                str(page or ""),
                str(len(extracted.rows)),
                str(len(extracted.columns)),
                " | ".join(str(c) for c in extracted.columns)[:500],
            )

        console.print(table_info)
    else:
        console.print("\n[yellow]No tables exist in Extraction IR.[/yellow]")

    if document.warnings:
        warning_table = Table(title="Extraction warnings")
        warning_table.add_column("Code")
        warning_table.add_column("Message")
        warning_table.add_column("Page")

        for warning in document.warnings:
            warning_table.add_row(
                warning.code,
                warning.message[:500],
                str(
                    warning.locator.page
                    if warning.locator
                    else ""
                ),
            )

        console.print(warning_table)

    if document.text_blocks:
        console.print("\n[bold]Text sample[/bold]\n")

        remaining = max(0, text_limit)

        for block in document.text_blocks:
            if remaining <= 0:
                break

            text = (block.text or "").strip()

            if not text:
                continue

            page = (
                block.locator.page
                if block.locator
                else None
            )

            snippet = text[:remaining]

            console.print(
                f"[cyan]--- page {page} ---[/cyan]\n"
                f"{snippet}\n"
            )

            remaining -= len(snippet)

    return document
