from datetime import date
from pathlib import Path

from datetime import datetime

import typer
from rich.console import Console
from rich.table import Table

from src.ingestion.service import IngestionService
from src.processing.models import FilterRule, ProcessingConfig
from src.sources.automatic.harvester import AutomaticHarvester
from src.sources.connectors.http import GenericHTMLConnector
from src.sources.connectors.kazhydromet import (
    KazhydrometConnector,
    REGION_PAGES,
)
from src.sources.manual.folder import FolderIngestionService
from src.storage.silver import SilverStore


app = typer.Typer(no_args_is_help=True)
console = Console()


def print_dict(title: str, values: dict):
    table = Table(title=title)
    table.add_column("Property")
    table.add_column("Value")

    for key, value in values.items():
        table.add_row(str(key), str(value))

    console.print(table)


def parse_iso_date(value: str | None) -> date | None:
    if value is None:
        return None

    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise typer.BadParameter(
            f"Invalid date '{value}'. Use YYYY-MM-DD."
        ) from exc



def _processing_service_cls():
    """Import the pandas-heavy processing stack only when needed."""
    from src.processing.service import ProcessingService

    return ProcessingService



def _web_asset_reference_rows(source_result):
    rows = []
    discovered = source_result.get("discovered", []) if isinstance(source_result, dict) else []
    for item in discovered:
        if not isinstance(item, dict):
            continue
        metadata = item.get("metadata") or {}
        reference_status = metadata.get("reference_status")
        if not reference_status:
            continue
        rows.append({
            "status": item.get("status") or "",
            "reference_status": reference_status,
            "url": item.get("child_url") or "",
            "reason": metadata.get("reason") or "",
            "workflow_type": metadata.get("workflow_type") or "",
        })
    return rows


def _render_web_asset_references(console, source_name, source_result):
    from rich.table import Table

    rows = _web_asset_reference_rows(source_result)
    if not rows:
        return

    table = Table(title=f"References: {source_name}")
    table.add_column("Status")
    table.add_column("Reference Type")
    table.add_column("URL")
    table.add_column("Reason")
    table.add_column("Workflow")

    for row in rows:
        table.add_row(
            str(row["status"]),
            str(row["reference_status"]),
            str(row["url"]),
            str(row["reason"]),
            str(row["workflow_type"]),
        )

    console.print(table)


@app.command("inspect-file")
def inspect_file(
    path: Path = typer.Argument(
        ...,
        exists=True,
        file_okay=True,
        dir_okay=False,
        readable=True,
    ),
):
    service = IngestionService()
    print_dict("File inspection", service.inspect_local_file(path))


@app.command("ingest-file")
def ingest_file(
    path: Path = typer.Argument(
        ...,
        exists=True,
        file_okay=True,
        dir_okay=False,
        readable=True,
    ),
    source: str | None = typer.Option(None, "--source"),
    region: str | None = typer.Option(None, "--region"),
):
    service = IngestionService()

    asset = service.ingest_local_file(
        path,
        source_name=source,
        region_hint=region,
    )

    console.print("\n[bold green]Ingestion successful[/bold green]\n")

    print_dict(
        "Bronze asset",
        {
            "asset_id": asset.asset_id,
            "ingestion_id": asset.ingestion_id,
            "filename": asset.original_filename,
            "format": asset.detected_format.value,
            "mime": asset.detected_mime,
            "sha256": asset.sha256,
            "size_bytes": asset.size_bytes,
            "stored_path": asset.stored_path,
            "status": asset.status.value,
        },
    )


@app.command("parse-file")
def parse_file(
    path: Path = typer.Argument(
        ...,
        exists=True,
        file_okay=True,
        dir_okay=False,
        readable=True,
    ),
    source: str | None = typer.Option(None, "--source"),
    region: str | None = typer.Option(None, "--region"),
    sheet: str | None = typer.Option(None, "--sheet"),
    header_row: int | None = typer.Option(None, "--header-row"),
    max_rows: int | None = typer.Option(None, "--max-rows"),
):
    service = IngestionService()

    parser_config = {}

    if sheet is not None:
        parser_config["sheet"] = sheet

    if header_row is not None:
        parser_config["header_row"] = header_row

    if max_rows is not None:
        parser_config["max_rows"] = max_rows

    result = service.ingest_and_parse(
        path,
        source_name=source,
        region_hint=region,
        parser_config=parser_config,
    )

    asset = result["asset"]
    doc = result["document"]
    profile = result["profile"]
    validation = result["validation"]

    console.print("\n[bold green]Parse completed[/bold green]\n")

    print_dict(
        "Extraction summary",
        {
            "asset_id": asset.asset_id,
            "format": asset.detected_format.value,
            "parser": doc.parser_name,
            "tables": len(doc.tables),
            "text_blocks": len(doc.text_blocks),
            "record_groups": len(doc.record_groups),
            "spatial_features": len(doc.spatial_features),
            "images": len(doc.images),
            "linked_assets": len(doc.linked_assets),
            "schema_fingerprint": profile.schema_fingerprint,
            "validation": "VALID" if validation.valid else "INVALID",
            "extracted_path": result["extracted_path"],
            "profile_path": result["profile_path"],
        },
    )


@app.command("profile-file")
def profile_file(
    path: Path = typer.Argument(
        ...,
        exists=True,
        file_okay=True,
        dir_okay=False,
        readable=True,
    ),
    max_rows: int | None = typer.Option(None, "--max-rows"),
):
    service = IngestionService()

    parser_config = (
        {"max_rows": max_rows}
        if max_rows is not None
        else None
    )

    result = service.ingest_and_parse(
        path,
        parser_config=parser_config,
    )

    profile = result["profile"]

    console.print(
        f"\n[bold]Schema fingerprint:[/bold] "
        f"{profile.schema_fingerprint}\n"
    )

    for table_profile in profile.table_profiles:
        table = Table(
            title=f"{table_profile.name} ({table_profile.row_count} rows)"
        )
        table.add_column("Column")
        table.add_column("Type")
        table.add_column("Confidence")
        table.add_column("Null %")
        table.add_column("Unique")
        table.add_column("Samples")

        for column in table_profile.columns:
            table.add_row(
                column.name,
                column.inferred_type,
                f"{column.type_confidence:.2f}",
                f"{column.null_ratio * 100:.1f}%",
                str(column.unique_count),
                ", ".join(
                    str(v)[:30]
                    for v in column.samples[:4]
                ),
            )

        console.print(table)


@app.command("process-file")
def process_file(
    path: Path = typer.Argument(
        ...,
        exists=True,
        file_okay=True,
        dir_okay=False,
        readable=True,
    ),
    config: Path | None = typer.Option(
        None,
        "--config",
        exists=True,
        file_okay=True,
        dir_okay=False,
    ),
    sheet: str | None = typer.Option(None, "--sheet"),
    filter_expr: list[str] = typer.Option([], "--filter"),
    output_name: str | None = typer.Option(None, "--output-name"),
    max_rows: int | None = typer.Option(None, "--max-rows"),
):
    ingestion = IngestionService()
    processing = _processing_service_cls()()
    silver = SilverStore()

    if config is not None:
        processing_config = processing.load_config(config)
    else:
        rules = []

        for expression in filter_expr:
            if "=" not in expression:
                raise typer.BadParameter(
                    f"Invalid --filter '{expression}'. Use Column=Value."
                )

            column, value = expression.split("=", 1)

            rules.append(
                FilterRule(
                    column=column.strip(),
                    operator="equals",
                    value=value.strip(),
                )
            )

        processing_config = ProcessingConfig(
            sheet=sheet,
            filters=rules,
            output_name=output_name,
        )

    parser_config = {}

    if processing_config.sheet:
        parser_config["sheet"] = processing_config.sheet

    if processing_config.header_row is not None:
        parser_config["header_row"] = processing_config.header_row

    if max_rows is not None:
        parser_config["max_rows"] = max_rows

    result = ingestion.ingest_and_parse(
        path,
        parser_config=parser_config,
    )

    df, stats = processing.process_document(
        result["document"],
        processing_config,
    )

    outputs = silver.save(
        df,
        asset_id=result["asset"].asset_id,
        source_filename=result["asset"].original_filename,
        config=processing_config.model_dump(mode="json"),
        stats=stats,
        output_name=processing_config.output_name,
    )

    console.print("\n[bold green]Processing completed[/bold green]\n")

    print_dict(
        "Processing summary",
        {
            "asset_id": result["asset"].asset_id,
            "input_rows": stats["input_rows"],
            "output_rows": stats["output_rows"],
            "input_columns": stats["input_columns"],
            "output_columns": stats["output_columns"],
            "parquet": outputs["parquet"],
            "jsonl": outputs["jsonl"],
            "csv": outputs["csv"],
            "manifest": outputs["manifest"],
        },
    )


@app.command("ingest-folder")
def ingest_folder(
    path: Path = typer.Argument(
        ...,
        exists=True,
        file_okay=False,
        dir_okay=True,
        readable=True,
    ),
    recursive: bool = typer.Option(
        True,
        "--recursive/--no-recursive",
    ),
    parse: bool = typer.Option(
        True,
        "--parse/--no-parse",
    ),
    max_files: int | None = typer.Option(
        None,
        "--max-files",
    ),
):
    service = FolderIngestionService()

    results = service.ingest_folder(
        path,
        recursive=recursive,
        parse=parse,
        max_files=max_files,
    )

    table = Table(title="Folder ingestion")
    table.add_column("Status")
    table.add_column("Format")
    table.add_column("File")
    table.add_column("Asset")
    table.add_column("Error")

    for item in results:
        table.add_row(
            str(item.get("status")),
            str(item.get("format") or ""),
            str(item.get("path")),
            str(item.get("asset_id") or ""),
            str(item.get("error") or "")[:80],
        )

    console.print(table)

    print_dict(
        "Summary",
        {
            "total": len(results),
            "parsed": sum(item["status"] == "parsed" for item in results),
            "ingested": sum(item["status"] == "ingested" for item in results),
            "unsupported": sum(item["status"] == "unsupported" for item in results),
            "failed": sum(item["status"] == "failed" for item in results),
        },
    )


@app.command("discover-url")
def discover_url(
    url: str,
    start_date: str | None = typer.Option(None, "--start-date"),
    end_date: str | None = typer.Option(None, "--end-date"),
    limit: int = typer.Option(20, "--limit"),
):
    connector = GenericHTMLConnector()

    resources = connector.discover(
        url,
        start_date=parse_iso_date(start_date),
        end_date=parse_iso_date(end_date),
        limit=None if limit == 0 else limit,
    )

    table = Table(title="Discovered resources")
    table.add_column("Date")
    table.add_column("Format")
    table.add_column("Label")
    table.add_column("URL")

    for resource in resources:
        table.add_row(
            resource.publication_date.isoformat()
            if resource.publication_date
            else "",
            resource.suspected_format or "",
            resource.label or "",
            resource.url,
        )

    console.print(table)
    console.print(f"\nFound: {len(resources)}")


@app.command("harvest-url")
def harvest_url(
    url: str,
    start_date: str | None = typer.Option(None, "--start-date"),
    end_date: str | None = typer.Option(None, "--end-date"),
    limit: int = typer.Option(5, "--limit"),
    parse: bool = typer.Option(True, "--parse/--no-parse"),
):
    connector = GenericHTMLConnector()

    resources = connector.discover(
        url,
        start_date=parse_iso_date(start_date),
        end_date=parse_iso_date(end_date),
        limit=None if limit == 0 else limit,
    )

    harvester = AutomaticHarvester()
    results = harvester.harvest(resources, parse=parse)

    _print_harvest_results(results)


@app.command("discover-kazhydromet")
def discover_kazhydromet(
    region: str = typer.Option("all", "--region"),
    start_date: str = typer.Option(date(date.today().year - 2, 1, 1).isoformat(), "--start-date"),
    end_date: str = typer.Option(date.today().isoformat(), "--end-date"),
    limit: int = typer.Option(20, "--limit"),
):
    connector = KazhydrometConnector()

    if region == "all":
        regions = list(REGION_PAGES)
    else:
        regions = [region.lower()]

    resources = connector.discover(
        regions=regions,
        start_date=parse_iso_date(start_date),
        end_date=parse_iso_date(end_date),
        limit=None if limit == 0 else limit,
    )

    table = Table(title="Kazhydromet resources")
    table.add_column("Region")
    table.add_column("Date")
    table.add_column("Format")
    table.add_column("Label")
    table.add_column("URL")

    for resource in resources:
        table.add_row(
            resource.region or "",
            resource.publication_date.isoformat()
            if resource.publication_date
            else "",
            resource.suspected_format or "",
            resource.label or "",
            resource.url,
        )

    console.print(table)
    console.print(f"\nFound: {len(resources)}")


@app.command("harvest-kazhydromet")
def harvest_kazhydromet(
    region: str = typer.Option("all", "--region"),
    start_date: str = typer.Option(date(date.today().year - 2, 1, 1).isoformat(), "--start-date"),
    end_date: str = typer.Option(date.today().isoformat(), "--end-date"),
    limit: int = typer.Option(3, "--limit"),
    parse: bool = typer.Option(True, "--parse/--no-parse"),
):
    connector = KazhydrometConnector()

    if region == "all":
        regions = list(REGION_PAGES)
    else:
        regions = [region.lower()]

    resources = connector.discover(
        regions=regions,
        start_date=parse_iso_date(start_date),
        end_date=parse_iso_date(end_date),
        limit=None if limit == 0 else limit,
    )

    console.print(
        f"Discovered {len(resources)} resources. "
        f"Starting sequential download..."
    )

    harvester = AutomaticHarvester()
    results = harvester.harvest(
        resources,
        parse=parse,
    )

    _print_harvest_results(results)


def _print_harvest_results(results: list[dict]):
    table = Table(title="Harvest results")
    table.add_column("Status")
    table.add_column("Region")
    table.add_column("Date")
    table.add_column("Format")
    table.add_column("Parser")
    table.add_column("Asset")
    table.add_column("Error")

    for item in results:
        table.add_row(
            str(item.get("status") or ""),
            str(item.get("region") or ""),
            str(item.get("publication_date") or ""),
            str(item.get("format") or ""),
            str(item.get("parser") or ""),
            str(item.get("asset_id") or ""),
            str(item.get("error") or "")[:100],
        )

    console.print(table)

    print_dict(
        "Harvest summary",
        {
            "total": len(results),
            "parsed": sum(item["status"] == "parsed" for item in results),
            "ingested": sum(item["status"] == "ingested" for item in results),
            "failed": sum(item["status"] == "failed" for item in results),
        },
    )




@app.command("build-kazhydromet-silver")
def build_kazhydromet_silver(
    asset: list[str] = typer.Option(
        [],
        "--asset",
        help="Kazhydromet asset_id. Repeat for several assets.",
    ),
    all_assets: bool = typer.Option(
        False,
        "--all",
        help="Process every harvested Kazhydromet asset.",
    ),
):
    from src.cli_kazhydromet import (
        process_all_assets,
        process_one_asset,
    )

    if all_assets:
        process_all_assets()
        return

    if not asset:
        raise typer.BadParameter(
            "Use --asset asset_xxx or --all."
        )

    for asset_id in asset:
        process_one_asset(
            asset_id
        )



@app.command("inspect-extracted")
def inspect_extracted(
    asset: str = typer.Option(
        ...,
        "--asset",
        help="asset_id from Bronze/Extraction IR",
    ),
    text_limit: int = typer.Option(
        3000,
        "--text-limit",
        help="Maximum text characters to print",
    ),
):
    from src.cli_debug import inspect_extracted_asset

    inspect_extracted_asset(
        asset,
        text_limit=text_limit,
    )



@app.command("reparse-asset")
def reparse_asset_command(
    asset: str = typer.Option(
        ...,
        "--asset",
    ),
):
    from src.cli_reparse import (
        reparse_asset,
    )

    reparse_asset(
        asset
    )


@app.command("normalize-public-hydro-asset")
def normalize_public_hydro_asset_command(
    asset: str = typer.Option(..., "--asset"),
):
    """Extract source-quoted Samruk/KOREM facts into Bronze without canonical claims."""
    from src.sources.connectors.public_hydro_facts import normalize_asset

    console.print(normalize_asset(asset))


@app.command("load-samruk-moynak")
def load_samruk_moynak_command(asset: str = typer.Option(..., "--asset")):
    """Idempotently publish the explicitly sourced Moynak 2024 annual fact."""
    from src.sources.connectors.public_hydro_facts import load_samruk_moynak_to_dwh

    console.print(load_samruk_moynak_to_dwh(asset))


@app.command("load-korem-awards")
def load_korem_awards_command(asset: str = typer.Option(..., "--asset")):
    """Publish source-stated auction winners, capacities and prices."""
    from src.sources.connectors.public_hydro_facts import load_korem_awards_to_dwh

    console.print(load_korem_awards_to_dwh(asset))


@app.command("harvest-data-egov-water")
def harvest_data_egov_water_command():
    """Ingest the bounded public water-use dataset through Raw and parser stages."""
    from src.sources.connectors.data_egov_water import harvest_dataset, normalize_dataset

    manifest = harvest_dataset()
    console.print({**manifest, "normalized": normalize_dataset(manifest)})


@app.command("load-data-egov-water")
def load_data_egov_water_command():
    """Publish parsed water-use category values with explicit missing units/periods."""
    from src.sources.connectors.data_egov_water import load_dataset_to_dwh

    console.print(load_dataset_to_dwh())


@app.command("reparse-source")
def reparse_source_command(
    source: str = typer.Option(
        ...,
        "--source",
    ),
):
    from src.cli_reparse import (
        reparse_source,
    )

    reparse_source(
        source
    )



@app.command("inspect-evidence")
def inspect_evidence_command(
    asset: str = typer.Option(
        ...,
        "--asset",
    ),
    kind: str | None = typer.Option(
        None,
        "--kind",
        help=(
            "metadata, text_block, table_row, record, "
            "spatial_feature, linked_asset, image"
        ),
    ),
    limit: int = typer.Option(
        20,
        "--limit",
    ),
):
    from src.cli_evidence import inspect_evidence

    inspect_evidence(
        asset,
        kind=kind,
        limit=limit,
    )



@app.command("build-candidates")
def build_candidates_command(
    asset: str | None = typer.Option(
        None,
        "--asset",
    ),
    source: str | None = typer.Option(
        None,
        "--source",
    ),
):
    from src.cli_facts import (
        build_asset,
        build_source,
    )

    if asset:
        build_asset(
            asset
        )
        return

    if source:
        build_source(
            source
        )
        return

    raise typer.BadParameter(
        "Use --asset asset_xxx or --source source_name."
    )


@app.command("inspect-candidates")
def inspect_candidates_command(
    asset: str = typer.Option(
        ...,
        "--asset",
    ),
    limit: int = typer.Option(
        30,
        "--limit",
    ),
):
    from src.cli_facts import (
        inspect_facts,
    )

    inspect_facts(
        asset,
        limit=limit,
    )



@app.command("ocr-doctor")
def ocr_doctor_command(
    language: list[str] = typer.Option(
        [
            "kaz",
            "rus",
            "eng",
        ],
        "--language",
        help="Repeat to request multiple Tesseract language packs.",
    ),
):
    from src.cli_ocr import run_doctor

    run_doctor(
        language
    )


@app.command("ocr-asset")
def ocr_asset_command(
    asset: str = typer.Option(
        ...,
        "--asset",
    ),
    language: list[str] = typer.Option(
        [
            "kaz",
            "rus",
            "eng",
        ],
        "--language",
    ),
    dpi: int = typer.Option(
        300,
        "--dpi",
    ),
):
    from src.cli_ocr import ocr_asset

    ocr_asset(
        asset,
        languages=language,
        dpi=dpi,
    )


@app.command("ocr-source")
def ocr_source_command(
    source: str = typer.Option(
        ...,
        "--source",
    ),
    language: list[str] = typer.Option(
        [
            "kaz",
            "rus",
            "eng",
        ],
        "--language",
    ),
    dpi: int = typer.Option(
        300,
        "--dpi",
    ),
):
    from src.cli_ocr import ocr_source

    ocr_source(
        source,
        languages=language,
        dpi=dpi,
    )



@app.command("fact-extractors")
def fact_extractors_command():
    from src.cli_facts import (
        show_extractors,
    )

    show_extractors()



@app.command("validate-asset")
def validate_asset_command(
    asset: str = typer.Option(
        ...,
        "--asset",
    ),
):
    from src.cli_validation import (
        validate_asset,
    )

    validate_asset(
        asset
    )


@app.command("validate-source")
def validate_source_command(
    source: str = typer.Option(
        ...,
        "--source",
    ),
):
    from src.cli_validation import (
        validate_source,
    )

    validate_source(
        source
    )


@app.command("inspect-validated")
def inspect_validated_command(
    asset: str = typer.Option(
        ...,
        "--asset",
    ),
    limit: int = typer.Option(
        50,
        "--limit",
    ),
    decision: str | None = typer.Option(
        None,
        "--decision",
    ),
):
    from src.cli_validation import (
        inspect_validated,
    )

    inspect_validated(
        asset,
        limit=limit,
        decision=decision,
    )



@app.command("build-canonical")
def build_canonical_command(
    source: str | None = typer.Option(
        None,
        "--source",
    ),
    asset: str | None = typer.Option(
        None,
        "--asset",
    ),
):
    from src.cli_canonical import build_asset, build_source

    if asset:
        build_asset(asset)
        return

    if source:
        build_source(source)
        return

    raise typer.BadParameter(
        "Provide --source or --asset."
    )


@app.command("inspect-entities")
def inspect_entities_command(
    limit: int = typer.Option(
        50,
        "--limit",
    ),
):
    from src.cli_canonical import inspect_entities
    inspect_entities(limit=limit)


@app.command("inspect-canonical")
def inspect_canonical_command(
    asset: str = typer.Option(
        ...,
        "--asset",
    ),
    limit: int = typer.Option(
        50,
        "--limit",
    ),
):
    from src.cli_canonical import inspect_facts
    inspect_facts(asset, limit=limit)



@app.command("dwh-doctor")
def dwh_doctor_command():
    from src.cli_dwh import doctor
    doctor()


@app.command("dwh-init")
def dwh_init_command():
    from src.cli_dwh import init_schema
    init_schema()


@app.command("dwh-load")
def dwh_load_command(
    source: str | None = typer.Option(
        None,
        "--source",
    ),
    asset: str | None = typer.Option(
        None,
        "--asset",
    ),
):
    from src.cli_dwh import load

    if not source and not asset:
        raise typer.BadParameter(
            "Provide --source or --asset."
        )

    load(
        source=source,
        asset=asset,
    )


@app.command("dwh-stats")
def dwh_stats_command():
    from src.cli_dwh import stats
    stats()


@app.command("inspect-dwh")
def inspect_dwh_command(
    limit: int = typer.Option(
        50,
        "--limit",
    ),
):
    from src.cli_dwh import inspect_observations
    inspect_observations(
        limit=limit
    )


@app.command("inspect-asset")
def inspect_asset_command(
    asset: str = typer.Option(
        ...,
        "--asset",
    ),
):
    from rich.console import Console
    from rich.table import Table
    from src.storage.catalog import AssetCatalog

    item = AssetCatalog().find_asset(asset)

    table = Table(title="Source asset")
    table.add_column("Property")
    table.add_column("Value")

    for key in [
        "asset_id",
        "source_name",
        "source_url",
        "publication_date",
        "region_hint",
        "original_filename",
        "detected_format",
        "detected_mime_type",
        "sha256",
        "bronze_path",
        "retrieved_at",
    ]:
        value = getattr(item, key, None)
        if hasattr(value, "value"):
            value = value.value
        table.add_row(
            key,
            str(value if value is not None else ""),
        )

    Console().print(table)



@app.command("canonical-cleanup-entities")
def canonical_cleanup_entities_command(
    source: str | None = typer.Option(
        None,
        "--source",
    ),
):
    from src.cli_canonical_cleanup import cleanup_entities

    cleanup_entities(
        source_name=source
    )



@app.command("semantic-adapters")
def semantic_adapters_command():
    from src.cli_semantics import adapters
    adapters()


@app.command("build-semantic")
def build_semantic_command(
    source: str = typer.Option(
        ...,
        "--source",
    ),
):
    from src.cli_semantics import build_source

    build_source(
        source
    )


@app.command("inspect-relations")
def inspect_relations_command(
    limit: int = typer.Option(
        50,
        "--limit",
    ),
):
    from src.cli_semantics import inspect_relations

    inspect_relations(
        limit=limit
    )


@app.command("inspect-assertions")
def inspect_assertions_command(
    limit: int = typer.Option(
        50,
        "--limit",
    ),
):
    from src.cli_semantics import inspect_assertions

    inspect_assertions(
        limit=limit
    )



@app.command("graph-build")
def graph_build_command():
    from src.cli_graph import build
    build()


@app.command("graph-inspect-local")
def graph_inspect_local_command(
    limit: int = typer.Option(
        30,
        "--limit",
    ),
):
    from src.cli_graph import inspect_local

    inspect_local(
        limit=limit
    )


@app.command("graph-doctor")
def graph_doctor_command():
    from src.cli_graph import doctor
    doctor()


@app.command("graph-init")
def graph_init_command():
    from src.cli_graph import init
    init()


@app.command("graph-load")
def graph_load_command():
    from src.cli_graph import load
    load()


@app.command("graph-stats")
def graph_stats_command():
    from src.cli_graph import stats
    stats()


@app.command("inspect-graphdb")
def inspect_graphdb_command(
    limit: int = typer.Option(
        50,
        "--limit",
    ),
):
    from src.cli_graph import inspect_db

    inspect_db(
        limit=limit
    )



@app.command("web-sources")
def web_sources_command():
    from src.cli_web import sources

    sources()


@app.command("crawl-web")
def crawl_web_command(
    source: str = typer.Argument(...),
    max_depth: int = typer.Option(
        1,
        "--max-depth",
    ),
    max_pages: int = typer.Option(
        25,
        "--max-pages",
    ),
    max_resources: int = typer.Option(
        200,
        "--max-resources",
    ),
    interval: float = typer.Option(
        0.75,
        "--interval",
    ),
    respect_robots: bool = typer.Option(
        True,
        "--respect-robots/--ignore-robots",
    ),
):
    from src.cli_web import crawl

    crawl(
        source,
        max_depth=max_depth,
        max_pages=max_pages,
        max_resources=max_resources,
        interval=interval,
        respect_robots=respect_robots,
    )


@app.command("harvest-web")
def harvest_web_command(
    source: str = typer.Argument(...),
    max_depth: int = typer.Option(
        0,
        "--max-depth",
    ),
    max_pages: int = typer.Option(
        1,
        "--max-pages",
    ),
    max_resources: int = typer.Option(
        30,
        "--max-resources",
    ),
    interval: float = typer.Option(
        0.75,
        "--interval",
    ),
    respect_robots: bool = typer.Option(
        True,
        "--respect-robots/--ignore-robots",
    ),
    parse: bool = typer.Option(
        True,
        "--parse/--no-parse",
    ),
    start_date: str = typer.Option(
        date(date.today().year - 2, 1, 1).isoformat(),
        "--start-date",
    ),
    end_date: str = typer.Option(
        date.today().isoformat(),
        "--end-date",
    ),
    kind: list[str] = typer.Option(
        [],
        "--kind",
        help=(
            "Optional resource kind filter. "
            "Repeat, e.g. --kind page_snapshot --kind file"
        ),
    ),
    relevance_term: list[str] = typer.Option(
        [],
        "--relevance-term",
        help=(
            "Optional URL/title relevance filter. Repeat for multiple terms."
        ),
    ),
    fail_on_partial: bool = typer.Option(
        False,
        "--fail-on-partial",
        help="Return non-zero if any selected resource fails harvest/parse.",
    ),
    min_selected: int = typer.Option(
        0,
        "--min-selected",
        min=0,
        help=(
            "Return non-zero when discovery selects fewer than this many "
            "resources. Useful for scoped crawls that must not silently "
            "succeed with zero relevant assets."
        ),
    ),
):
    from src.cli_web import harvest

    summary = harvest(
        source,
        max_depth=max_depth,
        max_pages=max_pages,
        max_resources=max_resources,
        interval=interval,
        respect_robots=respect_robots,
        parse=parse,
        kinds=kind,
        relevance_terms=relevance_term,
        start_date=parse_iso_date(start_date),
        end_date=parse_iso_date(end_date),
    )

    if summary and int(summary.get("selected_resources", 0)) < min_selected:
        console.print(
            "[yellow]Harvest relevance guard failed:[/yellow] "
            f"selected_resources={int(summary.get('selected_resources', 0))} "
            f"< min_selected={min_selected}"
        )
        raise typer.Exit(code=3)

    if fail_on_partial and summary and int(summary.get("failed", 0)) > 0:
        raise typer.Exit(code=2)



@app.command("web-semantic-adapters")
def web_semantic_adapters_command():
    from src.cli_web_semantics import adapters

    adapters()


@app.command("web-semantic-preview")
def web_semantic_preview_command(
    source: str = typer.Argument(...),
):
    from src.cli_web_semantics import preview

    preview(
        source
    )



@app.command("web-pipeline-run")
def web_pipeline_run_command(
    source: str = typer.Argument(...),
):
    from src.cli_web_pipeline import run_pipeline

    run_pipeline(source)


@app.command("inspect-web-candidates")
def inspect_web_candidates_command(
    source: str = typer.Argument(...),
    limit: int = typer.Option(
        50,
        "--limit",
    ),
):
    from src.cli_web_pipeline import inspect_candidates

    inspect_candidates(
        source,
        limit=limit,
    )


@app.command("inspect-web-canonical")
def inspect_web_canonical_command(
    source: str = typer.Argument(...),
    limit: int = typer.Option(
        50,
        "--limit",
    ),
):
    from src.cli_web_pipeline import inspect_canonical

    inspect_canonical(
        source,
        limit=limit,
    )



@app.command("web-entities-resolve")
def web_entities_resolve_command(
    source: str = typer.Argument(...),
    apply: bool = typer.Option(
        False,
        "--apply",
        help=(
            "Write unresolved exact entities into the existing "
            "global canonical registry."
        ),
    ),
):
    from src.cli_web_global_entities import resolve

    resolve(
        source,
        apply=apply,
    )


@app.command("inspect-web-global")
def inspect_web_global_command(
    source: str = typer.Argument(...),
):
    from src.cli_web_global_entities import inspect

    inspect(
        source
    )



@app.command("web-projection-preflight")
def web_projection_preflight_command():
    from src.cli_web_projection import preflight
    preflight()



@app.command("web-project")
def web_project_command(
    apply: bool = typer.Option(
        False,
        "--apply",
        help="Write projection into PostgreSQL and the dedicated web GraphDB named graph.",
    ),
):
    from src.cli_web_projection_apply import run

    run(
        apply=apply
    )



@app.command("web-refresh")
def web_refresh_command(
    apply: bool = typer.Option(
        False,
        "--apply",
        help="Persist refresh/version/freshness state.",
    ),
    no_snapshots: bool = typer.Option(
        False,
        "--no-snapshots",
        help="Do not fetch immutable Bronze HTML snapshots.",
    ),
):
    from src.cli_web_refresh import refresh

    refresh(
        apply=apply,
        fetch_snapshots=not no_snapshots,
    )


@app.command("inspect-web-refresh")
def inspect_web_refresh_command():
    from src.cli_web_refresh import inspect_state

    inspect_state()



@app.command("web-refresh-project")
def web_refresh_project_command(
    apply: bool = typer.Option(
        False,
        "--apply",
        help="Persist refresh state and project only NEW/CHANGED facts.",
    ),
    no_snapshots: bool = typer.Option(
        False,
        "--no-snapshots",
        help="Skip fetching new Bronze HTML snapshots.",
    ),
):
    from src.cli_web_refresh_incremental import run

    run(
        apply=apply,
        fetch_snapshots=not no_snapshots,
    )



@app.command("verify-web-change-flow")
def verify_web_change_flow_command():
    from src.cli_web_change_verify import run
    run()



@app.command("web-relations-preview")
def web_relations_preview_command():
    from src.cli_web_relations import run

    run()



@app.command("web-relations-canonical")
def web_relations_canonical_command(
    apply: bool = typer.Option(
        False,
        "--apply",
        help="Persist VALIDATED web relations and assertions into canonical storage.",
    ),
    offline: bool = typer.Option(False, "--offline", help="Use the latest stored semantic previews; no external requests."),
):
    from src.cli_web_relations_canonical import run

    run(
        apply=apply, offline=offline
    )



@app.command("reconcile-web-relations")
def reconcile_web_relations_command(
    apply: bool = typer.Option(
        False,
        "--apply",
        help="Merge temporary root web relations into the official semantic canonical store.",
    ),
):
    from src.cli_web_relations_reconcile import run

    run(
        apply=apply
    )



@app.command("web-relations-graph")
def web_relations_graph_command(
    apply: bool = typer.Option(
        False,
        "--apply",
        help="Project V13.6B web canonical relations/assertions to dedicated GraphDB named graphs.",
    ),
):
    from src.cli_web_relations_graph import run

    run(
        apply=apply
    )



@app.command("web-assets-run")
def web_assets_run_command(
    apply: bool = typer.Option(
        False,
        "--apply",
        help="Download eligible child assets into immutable Bronze and update state.",
    ),
    no_parse: bool = typer.Option(
        False,
        "--no-parse",
        help="Download/store assets without invoking the existing parser registry.",
    ),
):
    from src.cli_web_assets import run

    run(
        apply=apply,
        parse_assets=not no_parse,
    )


@app.command("inspect-web-assets")
def inspect_web_assets_command():
    from src.cli_web_assets import inspect_state

    inspect_state()



@app.command("reconcile-web-assets-state")
def reconcile_web_assets_state_command(
    apply: bool = typer.Option(False, "--apply", help="Mark legacy static/noise web assets as IGNORED_NOISE without deleting Bronze."),
):
    from src.cli_web_assets import reconcile_state
    reconcile_state(apply=apply)



@app.command("promote-web-assets")
def promote_web_assets_command(
    apply: bool = typer.Option(
        False,
        "--apply",
        help="Write generic ingestion/evidence/candidate/validation/canonical staging artifacts.",
    ),
    source: str | None = typer.Option(
        None,
        "--source",
        help="Optional source_name filter.",
    ),
):
    from src.cli_web_asset_promotion import (
        run_web_asset_promotion,
    )

    run_web_asset_promotion(
        apply=apply,
        source_name=source,
    )



@app.command("run-full")
def run_full_command(
    apply: bool = typer.Option(
        False,
        "--apply",
        help=(
            "Persist pipeline changes. "
            "Default is DRY_RUN."
        ),
    ),
    source: str | None = typer.Option(
        None,
        "--source",
        help=(
            "Limit acquisition to one "
            "registered web source."
        ),
    ),
    changed_only: bool = typer.Option(
        False,
        "--changed-only",
        help=(
            "Skip child asset discovery "
            "and process incremental "
            "page/semantic changes only."
        ),
    ),
    stage_timeout: int = typer.Option(
        900,
        "--stage-timeout",
        min=1,
        help=(
            "Maximum seconds allowed "
            "for one pipeline stage."
        ),
    ),
    retries: int = typer.Option(
        2,
        "--retries",
        min=0,
        max=10,
        help=(
            "Retry count for transient "
            "stage failures."
        ),
    ),
    retry_backoff: float = typer.Option(
        3.0,
        "--retry-backoff",
        min=0.0,
        help=(
            "Base retry backoff "
            "in seconds."
        ),
    ),
):
    import typer

    from src.orchestration.full_run import (
        run_full,
    )

    result = run_full(
        apply=apply,
        source=source,
        changed_only=changed_only,
        stage_timeout_seconds=(
            stage_timeout
        ),
        retries=retries,
        retry_backoff_seconds=(
            retry_backoff
        ),
    )

    if result.failed:
        raise typer.Exit(
            code=1
        )



@app.command("production-check")
def production_check_command(
    strict: bool = typer.Option(
        False,
        "--strict",
        help=(
            "Return non-zero exit code "
            "for WARN checks as well as FAIL."
        ),
    ),
):
    from rich.console import Console
    from rich.table import Table

    from src.production.acceptance import (
        run_acceptance,
    )

    console = Console()

    result = run_acceptance()

    table = Table(
        title="V14.2 Production Acceptance"
    )

    table.add_column(
        "Status"
    )

    table.add_column(
        "Check"
    )

    table.add_column(
        "Message"
    )

    for check in result.checks:
        table.add_row(
            check.status,
            check.name,
            check.message,
        )

    console.print(
        table
    )

    console.print()
    console.print(
        f"PASS : {result.passed}"
    )

    console.print(
        f"WARN : {result.warned}"
    )

    console.print(
        f"FAIL : {result.failed}"
    )

    console.print(
        f"HEALTHY : {result.healthy}"
    )

    if result.failed:
        raise typer.Exit(
            code=1
        )

    if strict and result.warned:
        raise typer.Exit(
            code=2
        )



@app.command("production-run")
def production_run_command(
    changed_only: bool = typer.Option(
        False,
        "--changed-only",
        help=(
            "Run the production job without "
            "child asset discovery."
        ),
    ),
    stage_timeout: int = typer.Option(
        900,
        "--stage-timeout",
        min=1,
        help=(
            "Maximum seconds allowed for "
            "each run-full stage."
        ),
    ),
    retries: int = typer.Option(
        2,
        "--retries",
        min=0,
        max=10,
        help=(
            "Retry count forwarded to "
            "run-full."
        ),
    ),
    retry_backoff: float = typer.Option(
        3.0,
        "--retry-backoff",
        min=0.0,
        help=(
            "Retry backoff forwarded to "
            "run-full."
        ),
    ),
):
    from src.orchestration.scheduled_job import (
        ProductionRunner,
    )

    result = ProductionRunner(
        changed_only=changed_only,
        stage_timeout=stage_timeout,
        retries=retries,
        retry_backoff=retry_backoff,
    ).run()

    if result.exit_code:
        raise typer.Exit(
            code=result.exit_code
        )



@app.command("cleanup-production")
def cleanup_production_command(
    apply: bool = typer.Option(
        False,
        "--apply",
        help=(
            "Delete eligible old operational "
            "artifacts. Default is DRY_RUN."
        ),
    ),
    orchestration_days: int = typer.Option(
        30,
        "--orchestration-days",
        min=1,
        help=(
            "Retention period for run reports "
            "and JSONL logs."
        ),
    ),
    backup_days: int = typer.Option(
        60,
        "--backup-days",
        min=1,
        help=(
            "Retention period for old canonical "
            "backup JSONL files."
        ),
    ),
):
    from rich.console import Console
    from rich.table import Table

    from src.operations.retention import (
        run_cleanup,
    )

    result = run_cleanup(
        apply=apply,
        orchestration_days=(
            orchestration_days
        ),
        backup_days=backup_days,
    )

    console = Console()

    table = Table(
        title=(
            "V14.4 Production Retention "
            + (
                "APPLY"
                if apply
                else "DRY_RUN"
            )
        )
    )

    table.add_column(
        "Category"
    )

    table.add_column(
        "Age days"
    )

    table.add_column(
        "Deleted"
    )

    table.add_column(
        "Path"
    )

    for item in result.items:
        table.add_row(
            item.category,
            str(item.age_days),
            str(item.deleted),
            item.path,
        )

    console.print(
        table
    )

    console.print()

    console.print(
        f"eligible : "
        f"{result.eligible}"
    )

    console.print(
        f"deleted  : "
        f"{result.deleted}"
    )

    console.print(
        f"mode     : "
        f"{'APPLY' if apply else 'DRY_RUN'}"
    )


@app.command("scheduler-info")
def scheduler_info_command():

    import sys

    from pathlib import Path

    python_exe = Path(
        sys.executable
    ).resolve()

    project_dir = Path.cwd().resolve()

    console.print(
        "\nV14.4 Windows Task Scheduler\n"
    )

    console.print(
        "Program/script:"
    )

    console.print(
        str(python_exe)
    )

    console.print()

    console.print(
        "Arguments:"
    )

    console.print(
        "-m src.cli production-run"
    )

    console.print()

    console.print(
        "Start in:"
    )

    console.print(
        str(project_dir)
    )

    console.print()

    console.print(
        "Suggested cadence:"
    )

    console.print(
        "  Full production-run: daily"
    )

    console.print(
        "  Optional changed-only: "
        "every 4-6 hours"
    )

    console.print()

    console.print(
        "Exit code 0 = healthy."
    )

    console.print(
        "Non-zero = pipeline or "
        "acceptance failure."
    )



@app.command("backfill")
def backfill_command(
    source: str = typer.Option(
        "kazhydromet",
        "--source",
        help=(
            "Historical source adapter. "
            "V14.5A supports kazhydromet."
        ),
    ),
    from_date: str = typer.Option(
        date(date.today().year - 2, 1, 1).isoformat(),
        "--from-date",
        help="Inclusive YYYY-MM-DD start date.",
    ),
    to_date: str = typer.Option(
        datetime.now().date().isoformat(),
        "--to-date",
        help="Inclusive YYYY-MM-DD end date.",
    ),
    apply: bool = typer.Option(
        False,
        "--apply",
        help=(
            "Download and parse discovered "
            "historical assets. Default is DRY_RUN."
        ),
    ),
    max_items: int | None = typer.Option(
        None,
        "--max-items",
        min=1,
        help=(
            "Limit selected historical assets. "
            "Useful for safe test runs."
        ),
    ),
):
    from rich.console import Console
    from rich.table import Table

    from src.backfill.service import (
        run_backfill,
    )

    console = Console()

    result = run_backfill(
        source=source,
        from_date=from_date,
        to_date=to_date,
        apply=apply,
        max_items=max_items,
    )

    table = Table(
        title=(
            "V14.5 Historical Backfill "
            + (
                "APPLY"
                if apply
                else "DRY_RUN"
            )
        )
    )

    table.add_column(
        "Status"
    )

    table.add_column(
        "Date"
    )

    table.add_column(
        "Source"
    )

    table.add_column(
        "Asset"
    )

    table.add_column(
        "URL"
    )

    for item in result.items:
        table.add_row(
            item.status,
            item.publication_date,
            item.source,
            (
                item.generic_asset_id
                or ""
            ),
            item.url,
        )

    console.print(
        table
    )

    console.print()

    console.print(
        f"source        : {result.source}"
    )

    console.print(
        f"from          : {result.from_date}"
    )

    console.print(
        f"to            : {result.to_date}"
    )

    console.print(
        f"discovered    : {result.discovered}"
    )

    console.print(
        f"selected      : {result.selected}"
    )

    console.print(
        f"already_known : {result.already_known}"
    )

    console.print(
        f"downloaded    : {result.downloaded}"
    )

    console.print(
        f"reused_content: {result.reused_content}"
    )

    console.print(
        f"ingested      : {result.ingested}"
    )

    console.print(
        f"parsed        : {result.parsed}"
    )

    console.print(
        f"failed        : {result.failed}"
    )

    console.print(
        f"mode          : "
        f"{'APPLY' if apply else 'DRY_RUN'}"
    )



@app.command("backfill-full")
def backfill_full_command(
    source: str = typer.Option(
        "kazhydromet",
        "--source",
        help=(
            "Historical source adapter."
        ),
    ),
    from_date: str = typer.Option(
        ...,
        "--from-date",
        help=(
            "Inclusive start date "
            "YYYY-MM-DD."
        ),
    ),
    to_date: str = typer.Option(
        ...,
        "--to-date",
        help=(
            "Inclusive end date "
            "YYYY-MM-DD."
        ),
    ),
    apply: bool = typer.Option(
        False,
        "--apply",
        help=(
            "Execute complete historical "
            "ingestion pipeline."
        ),
    ),
    max_items: int | None = typer.Option(
        None,
        "--max-items",
        min=1,
        help=(
            "Optional historical asset "
            "limit for safe testing."
        ),
    ),
    dpi: int = typer.Option(
        300,
        "--dpi",
        min=72,
        help=(
            "OCR rendering DPI."
        ),
    ),
    no_ocr: bool = typer.Option(
        False,
        "--no-ocr",
        help=(
            "Disable OCR stage."
        ),
    ),
    no_graph: bool = typer.Option(
        False,
        "--no-graph",
        help=(
            "Disable GraphDB build/load."
        ),
    ),
    no_check: bool = typer.Option(
        False,
        "--no-check",
        help=(
            "Disable final strict "
            "production check."
        ),
    ),
):
    from rich.console import Console
    from rich.table import Table

    from src.backfill.full_pipeline import (
        run_full_backfill,
    )

    console = Console()

    result = run_full_backfill(
        source=source,
        from_date=from_date,
        to_date=to_date,
        apply=apply,
        max_items=max_items,
        dpi=dpi,
        run_ocr=not no_ocr,
        run_graph=not no_graph,
        strict_check=not no_check,
    )

    table = Table(
        title=(
            "V14.5D Asset-Scoped Historical "
            "Backfill Pipeline"
        )
    )

    table.add_column(
        "Status"
    )

    table.add_column(
        "Stage"
    )

    table.add_column(
        "Seconds",
        justify="right",
    )

    table.add_column(
        "Error"
    )

    for stage in result.stages:
        table.add_row(
            stage.status,
            stage.name,
            str(
                stage.duration_seconds
            ),
            stage.error or "",
        )

    console.print(
        table
    )

    console.print()

    console.print(
        f"source  : {result.source}"
    )

    console.print(
        f"from    : {result.from_date}"
    )

    console.print(
        f"to      : {result.to_date}"
    )

    console.print(
        f"mode    : "
        f"{'APPLY' if result.apply else 'DRY_RUN'}"
    )
    console.print(
        f"assets  : {len(result.selected_assets)}"
    )

    console.print(
        f"success : {result.success}"
    )

    console.print(
        f"failed  : {result.failed}"
    )

    console.print(
        f"skipped : {result.skipped}"
    )

    if result.report_path:
        console.print(
            f"report  : "
            f"{result.report_path}"
        )

    if result.failed:
        raise typer.Exit(
            code=1
        )


@app.command("ingest-all")
def ingest_all_command(
    from_date: str = typer.Option(
        ...,
        "--from-date",
        help="Inclusive historical start date YYYY-MM-DD.",
    ),
    to_date: str = typer.Option(
        ...,
        "--to-date",
        help="Inclusive historical end date YYYY-MM-DD.",
    ),
    apply: bool = typer.Option(
        False,
        "--apply",
        help="Execute all currently supported source ingestion paths.",
    ),
    max_historical_items: int | None = typer.Option(
        None,
        "--max-historical-items",
        min=1,
        help="Optional Kazhydromet historical asset limit for smoke tests.",
    ),
    dpi: int = typer.Option(
        300,
        "--dpi",
        min=72,
        help="OCR DPI for historical scanned assets.",
    ),
    no_wiki: bool = typer.Option(
        False,
        "--no-wiki",
        help="Skip GEM Wiki Data Lake harvest.",
    ),
    no_ocr: bool = typer.Option(
        False,
        "--no-ocr",
        help="Disable historical Kazhydromet OCR.",
    ),
    datainfoparse_zip: str | None = typer.Option(
        None,
        "--datainfoparse-zip",
        help=(
            "Optional DataInfoParse ZIP. If omitted, DATAINFOPARSE_ZIP "
            "environment variable is used. The bundle is processed after "
            "the normal all-source pipeline and then PostgreSQL + GraphDB "
            "are finalized."
        ),
    ),
    datainfoparse_ocr: bool = typer.Option(
        False,
        "--datainfoparse-ocr",
        help=(
            "Also OCR scanned PDFs inside DataInfoParse during APPLY. "
            "Off by default because it is expensive."
        ),
    ),
):
    from rich.console import Console
    from rich.table import Table

    from src.orchestration.all_sources import run_all_sources
    from src.orchestration.datainfoparse_tail import (
        execute_tail,
        resolve_datainfoparse_input,
    )

    console = Console()

    result = run_all_sources(
        from_date=from_date,
        to_date=to_date,
        apply=apply,
        max_historical_items=max_historical_items,
        dpi=dpi,
        include_gem_wiki=not no_wiki,
        run_ocr=not no_ocr,
    )

    table = Table(
        title="All-Source Super Parser"
    )
    table.add_column("Status")
    table.add_column("Source")
    table.add_column("Stage")
    table.add_column(
        "Seconds",
        justify="right",
    )
    table.add_column("Error")

    for stage in result.stages:
        table.add_row(
            stage.status,
            stage.source,
            stage.name,
            str(stage.duration_seconds),
            stage.error or "",
        )

    console.print(table)
    console.print()
    console.print(
        f"from     : {result.from_date}"
    )
    console.print(
        f"to       : {result.to_date}"
    )
    console.print(
        f"mode     : {'APPLY' if result.apply else 'DRY_RUN'}"
    )
    console.print(
        f"sources  : {', '.join(result.sources)}"
    )
    console.print(
        f"success  : {result.success}"
    )
    console.print(
        f"failed   : {result.failed}"
    )
    console.print(
        f"warnings : {result.warnings}"
    )
    console.print(
        f"skipped  : {result.skipped}"
    )

    if result.report_path:
        console.print(
            f"report   : {result.report_path}"
        )

    bundle_zip = resolve_datainfoparse_input(
        datainfoparse_zip
    )

    hydroposts_path = Path("HydroPosts_IBB.zip")
    hydroposts_value = str(hydroposts_path.resolve()) if hydroposts_path.is_file() else None
    hydro_registry_path = Path("Сводная (БИН, местоположение) (1) (1).xlsx")
    hydro_registry_value = str(hydro_registry_path.resolve()) if hydro_registry_path.is_file() else None

    if not bundle_zip and not hydroposts_value:
        console.print()
        console.print(
            "[yellow]DataInfoParse bundle: SKIPPED "
            "(use --datainfoparse-zip or DATAINFOPARSE_ZIP)[/yellow]"
        )
        if result.failed:
            raise typer.Exit(code=1)
        return

    console.print()
    console.print(
        f"DataInfoParse input: {bundle_zip}"
    )

    tail = execute_tail(
        bundle_zip,
        apply=apply,
        ocr_scanned=datainfoparse_ocr,
        hydroposts_path=hydroposts_value,
        hydro_registry_path=hydro_registry_value,
    )

    tail_table = Table(
        title="DataInfoParse + PostgreSQL + GraphDB Finalization"
    )
    tail_table.add_column("Status")
    tail_table.add_column("Stage")
    tail_table.add_column(
        "Seconds",
        justify="right",
    )
    tail_table.add_column("Error")

    for stage in tail:
        tail_table.add_row(
            stage.status,
            stage.name,
            str(stage.seconds),
            stage.error or "",
        )

    console.print(
        tail_table
    )

    if result.failed or any(
        stage.status == "FAILED"
        for stage in tail
    ):
        raise typer.Exit(code=1)

# Additional Kazhydromet water-source discovery commands.
from src.cli_kazhydromet_water import register_kazhydromet_water_commands

register_kazhydromet_water_commands(app)


# Curated Ili-Balkhash hydropost registry / historical observations.
from src.cli_hydroposts_ibb import register_hydroposts_ibb_commands

register_hydroposts_ibb_commands(app)


# National Kazakhstan water publication, DWH/KG projection, and coverage audit.
from src.cli_kazakhstan_water import register_kazakhstan_water_commands

register_kazakhstan_water_commands(app)


# Official weather-model discovery and bounded synchronization.
from src.cli_forecast import register_forecast_commands

register_forecast_commands(app)


# Read-only national coverage report for persisted satellite products.
from src.cli_satellite import register_satellite_commands

register_satellite_commands(app)


from src.cli_basin import register_basin_commands

register_basin_commands(app)


if __name__ == "__main__":
    app()
