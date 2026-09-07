from rich.console import Console
from rich.table import Table

from src.web_refresh.incremental_projection import WebIncrementalProjectionService

console = Console()


def run(
    *,
    apply: bool,
    fetch_snapshots: bool,
):
    result, path = WebIncrementalProjectionService().run(
        apply=apply,
        fetch_snapshots=fetch_snapshots,
    )

    projection = result["projection"]
    dwh = projection["dwh"]

    table = Table(
        title="V13.5.1 Incremental Projection " + result["mode"]
    )
    table.add_column("Property")
    table.add_column("Value")

    values = {
        "mode": result["mode"],
        "facts_seen": result["refresh"]["facts_seen"],
        "new": result["refresh"]["event_counts"].get("NEW", 0),
        "unchanged": result["refresh"]["event_counts"].get("UNCHANGED", 0),
        "changed": result["refresh"]["event_counts"].get("CHANGED", 0),
        "missing": result["refresh"]["event_counts"].get("MISSING", 0),
        "projectable_events": projection["projectable_events"],
        "selected_facts": projection["selected_facts"],
        "numeric_facts": projection["numeric_facts"],
        "metadata_skipped": projection["metadata_skipped"],
        "observations_inserted": dwh["observations_inserted"],
        "observations_reused": dwh["observations_reused"],
        "provenance_inserted": dwh["provenance_inserted"],
        "provenance_reused": dwh["provenance_reused"],
        "superseded_updated": projection["superseded"]["updated"],
        "current_marked": projection["current_marked"],
        "graph_reloaded": projection["graph_reloaded"],
        "saved": str(path),
    }

    for key, value in values.items():
        table.add_row(str(key), str(value))

    console.print(table)

    hashes = Table(title="Raw vs semantic change")
    for column in [
        "Source",
        "Raw changed",
        "Semantic changed",
        "Semantic SHA256",
    ]:
        hashes.add_column(column)

    raw_by_source = {
        item["source_name"]: item
        for item in result["refresh"]["snapshots"]
    }

    for source_name, info in result["semantic_fingerprints"].items():
        raw = raw_by_source.get(source_name, {})
        hashes.add_row(
            source_name,
            str(raw.get("changed")),
            str(info["semantic_changed"]),
            info["semantic_sha256"][:16],
        )

    console.print(hashes)

    counts = Table(title="DWH counts")
    counts.add_column("Table")
    counts.add_column("Before")
    counts.add_column("After")

    for table_name, before in result["dwh_before"].items():
        counts.add_row(
            table_name,
            str(before),
            str(result["dwh_after"][table_name]),
        )

    console.print(counts)
