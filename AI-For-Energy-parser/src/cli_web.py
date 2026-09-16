from __future__ import annotations

from datetime import date

from rich.console import Console
from rich.table import Table

from src.sources.automatic.web_harvester import WebSourceHarvester
from src.sources.connectors.web_registry import WebConnectorRegistry


console = Console()


def sources():
    registry = (
        WebConnectorRegistry()
    )

    table = Table(
        title="Registered web sources"
    )

    table.add_column(
        "Name"
    )
    table.add_column(
        "Connector"
    )
    table.add_column(
        "Label"
    )
    table.add_column(
        "Seed URL"
    )

    for name in registry.names():
        item = registry.get(
            name
        )

        table.add_row(
            item.name,
            item.connector_kind,
            item.label,
            item.seed_urls[0],
        )

    console.print(
        table
    )


def crawl(
    source: str,
    *,
    max_depth: int,
    max_pages: int,
    max_resources: int,
    interval: float,
    respect_robots: bool,
):
    service = (
        WebSourceHarvester()
    )

    run, manifest_path = (
        service.crawl_source(
            source,
            max_depth=max_depth,
            max_pages=max_pages,
            max_resources=max_resources,
            request_interval_seconds=(
                interval
            ),
            respect_robots=(
                respect_robots
            ),
        )
    )

    summary = Table(
        title="Web crawl summary"
    )

    summary.add_column(
        "Property"
    )

    summary.add_column(
        "Value"
    )

    values = {
        "run_id":
        run.run_id,

        "source":
        run.source_name,

        "pages_visited":
        run.pages_visited,

        "resources":
        len(
            run.resources
        ),

        "errors":
        run.errors,

        "warnings":
        len(
            run.warnings
        ),

        "manifest":
        manifest_path,
    }

    for key, value in (
        values.items()
    ):
        summary.add_row(
            str(
                key
            ),
            str(
                value
            ),
        )

    console.print(
        summary
    )

    resource_table = Table(
        title="Discovered web resources"
    )

    resource_table.add_column(
        "Kind"
    )
    resource_table.add_column(
        "Format"
    )
    resource_table.add_column(
        "Label"
    )
    resource_table.add_column(
        "Discovered from"
    )
    resource_table.add_column(
        "URL"
    )

    for resource in (
        run.resources[:100]
    ):
        resource_table.add_row(
            str(
                resource.metadata
                .get(
                    "resource_kind",
                    "",
                )
            ),
            str(
                resource.suspected_format
                or ""
            ),
            str(
                resource.label
                or ""
            )[:60],
            str(
                resource
                .source_page_url
                or ""
            )[:60],
            resource.url,
        )

    console.print(
        resource_table
    )

    if run.warnings:
        console.print(
            "\n[bold yellow]"
            "Crawler warnings:"
            "[/bold yellow]"
        )

        for warning in (
            run.warnings[:20]
        ):
            console.print(
                "- "
                + warning
            )


def _progress_event(
    event: dict,
):
    index = event.get(
        "index",
        "?",
    )

    total = event.get(
        "total",
        "?",
    )

    kind = str(
        event.get(
            "kind"
        )
        or "resource"
    )

    fmt = str(
        event.get(
            "format"
        )
        or ""
    )

    label = str(
        event.get(
            "label"
        )
        or ""
    ).strip()

    url = str(
        event.get(
            "url"
        )
        or ""
    )

    display_name = (
        label
        or url
    )

    if len(
        display_name
    ) > 90:
        display_name = (
            display_name[
                :87
            ]
            + "..."
        )

    if event.get(
        "event"
    ) == "start":
        mode = (
            "DOWNLOAD + PARSE"
            if event.get(
                "parse"
            )
            else "DOWNLOAD"
        )

        console.print(
            (
                f"[cyan][{index}/{total}]"
                f"[/cyan] "
                f"[bold]{mode}[/bold] "
                f"{kind}"
                + (
                    f"/{fmt}"
                    if fmt
                    else ""
                )
                + f"  {display_name}"
            )
        )

        return

    elapsed = float(
        event.get(
            "elapsed_seconds"
        )
        or 0.0
    )

    if event.get(
        "event"
    ) == "cancelled":
        console.print(
            (
                f"[yellow][{index}/{total}] "
                f"CANCELLED[/yellow] "
                f"after {elapsed:.2f}s"
            )
        )
        return

    status = str(
        event.get(
            "status"
        )
        or "unknown"
    )

    asset_id = str(
        event.get(
            "asset_id"
        )
        or ""
    )

    parser = str(
        event.get(
            "parser"
        )
        or ""
    )

    error = str(
        event.get(
            "error"
        )
        or ""
    )

    if status == "failed":
        console.print(
            (
                f"[red][{index}/{total}] "
                f"FAILED[/red] "
                f"{elapsed:.2f}s"
                + (
                    f"  {error[:160]}"
                    if error
                    else ""
                )
            )
        )
        return

    slow = (
        " [yellow](slow)[/yellow]"
        if elapsed >= 15.0
        else ""
    )

    console.print(
        (
            f"[green][{index}/{total}] "
            f"{status.upper()}[/green] "
            f"{elapsed:.2f}s"
            f"{slow}"
            + (
                f"  parser={parser}"
                if parser
                else ""
            )
            + (
                f"  asset={asset_id}"
                if asset_id
                else ""
            )
        )
    )


def harvest(
    source: str,
    *,
    max_depth: int,
    max_pages: int,
    max_resources: int,
    interval: float,
    respect_robots: bool,
    parse: bool,
    kinds: list[str] | None,
    relevance_terms: list[str] | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
):
    service = (
        WebSourceHarvester()
    )

    selected = (
        {
            item.strip()
            for item
            in kinds
            if item.strip()
        }
        if kinds
        else None
    )

    console.print(
        (
            "[bold]Starting web harvest[/bold] "
            f"source={source} "
            f"parse={parse} "
            f"limit={max_resources}"
            + (
                " kinds="
                + ",".join(
                    sorted(
                        selected
                    )
                )
                if selected
                else ""
            )
        )
    )

    console.print(
        (
            "[dim]Discovery runs first; "
            "then each selected resource is shown live.[/dim]"
        )
    )

    try:
        output = (
            service.harvest_source(
                source,
                max_depth=max_depth,
                max_pages=max_pages,
                max_resources=max_resources,
                request_interval_seconds=(
                    interval
                ),
                respect_robots=(
                    respect_robots
                ),
                parse=parse,
                resource_kinds=selected,
                relevance_terms=(
                    {
                        term.strip()
                        for term in (relevance_terms or [])
                        if term and term.strip()
                    }
                    or None
                ),
                progress_callback=(
                    _progress_event
                ),
                start_date=start_date,
                end_date=end_date,
            )
        )
    except KeyboardInterrupt:
        console.print(
            "\n[yellow]Harvest interrupted by user.[/yellow]"
        )
        console.print(
            (
                "[dim]Resources already committed to Bronze "
                "before interruption remain stored.[/dim]"
            )
        )
        return

    run = output[
        "crawl"
    ]

    results = output[
        "harvest_results"
    ]

    elapsed_values = [
        float(
            item.get(
                "elapsed_seconds"
            )
            or 0.0
        )
        for item
        in results
    ]

    summary = Table(
        title="Web harvest summary"
    )

    summary.add_column(
        "Property"
    )

    summary.add_column(
        "Value"
    )

    values = {
        "crawl_run":
        run.run_id,

        "pages_visited":
        run.pages_visited,

        "discovered_resources":
        len(
            run.resources
        ),

        "selected_resources":
        output.get(
            "selected_resources",
            len(
                results
            ),
        ),

        "harvest_attempted":
        len(
            results
        ),

        "parsed":
        sum(
            item.get(
                "status"
            )
            == "parsed"
            for item
            in results
        ),

        "ingested":
        sum(
            item.get(
                "status"
            )
            == "ingested"
            for item
            in results
        ),

        "failed":
        sum(
            item.get(
                "status"
            )
            == "failed"
            for item
            in results
        ),

        "harvest_seconds":
        output.get(
            "harvest_seconds",
            0,
        ),

        "slowest_seconds":
        (
            round(
                max(
                    elapsed_values
                ),
                3,
            )
            if elapsed_values
            else 0
        ),

        "manifest":
        output[
            "manifest_path"
        ],
    }

    for key, value in (
        values.items()
    ):
        summary.add_row(
            str(
                key
            ),
            str(
                value
            ),
        )

    console.print(
        summary
    )

    table = Table(
        title="Web harvest assets"
    )

    table.add_column(
        "Status"
    )
    table.add_column(
        "Kind"
    )
    table.add_column(
        "Format"
    )
    table.add_column(
        "Parser"
    )
    table.add_column(
        "Seconds",
        justify="right",
    )
    table.add_column(
        "Asset"
    )
    table.add_column(
        "URL"
    )
    table.add_column(
        "Error"
    )

    for item in (
        results[:100]
    ):
        table.add_row(
            str(
                item.get(
                    "status",
                    "",
                )
            ),
            str(
                item.get(
                    "resource_kind",
                    "",
                )
            ),
            str(
                item.get(
                    "format",
                    "",
                )
            ),
            str(
                item.get(
                    "parser",
                    "",
                )
            ),
            (
                f"{float(item.get('elapsed_seconds') or 0.0):.2f}"
            ),
            str(
                item.get(
                    "asset_id",
                    "",
                )
            ),
            str(
                item.get(
                    "url",
                    "",
                )
            )[:80],
            str(
                item.get(
                    "error",
                    "",
                )
                or ""
            )[:100],
        )

    console.print(
        table
    )

    return values
