from rich.console import Console
from rich.table import Table

from src.web_projection.preflight import WebProjectionPreflight

console = Console()


def preflight():
    result, path = WebProjectionPreflight().run()

    web = result["web"]
    postgres = result["postgres"]
    graph = result["graph"]

    summary = Table(title="V13.4 Web Projection Preflight")
    summary.add_column("Property")
    summary.add_column("Value")

    values = {
        "numeric_facts": len(web["numeric_facts"]),
        "skipped_facts": len(web["skipped_facts"]),
        "global_entities": len(web["entities"]),
        "postgres_ready": postgres.get("ready", False),
        "graph_ready": graph.get("ready", False),
        "writes_performed": False,
        "saved": str(path),
    }

    for key, value in values.items():
        summary.add_row(str(key), str(value))

    console.print(summary)

    facts = Table(title="Planned PostgreSQL numeric facts")
    for column in [
        "Entity ID", "Subject", "Parameter", "Value",
        "Unit", "Date/Year", "Comparator",
    ]:
        facts.add_column(column)

    for item in web["numeric_facts"]:
        period = (
            item.get("observed_date")
            or item.get("period_year")
            or ""
        )
        facts.add_row(
            str(item.get("global_entity_id", "")),
            str(item.get("resolved_canonical_name", item.get("subject_name", ""))),
            str(item.get("parameter", "")),
            str(item.get("value", "")),
            str(item.get("unit", "")),
            str(period),
            str(item.get("comparator") or ""),
        )

    console.print(facts)

    skipped = Table(title="Skipped metadata / non-numeric facts")
    for column in ["Subject", "Parameter", "Value", "Reason"]:
        skipped.add_column(column)

    for item in web["skipped_facts"]:
        skipped.add_row(
            str(item.get("subject_name", "")),
            str(item.get("parameter", "")),
            str(item.get("value_text") or item.get("value") or ""),
            str(item.get("skip_reason", "")),
        )

    console.print(skipped)

    entities = Table(title="Planned GraphDB entities")
    for column in ["Entity ID", "Type", "Name", "Status"]:
        entities.add_column(column)

    for item in web["entities"]:
        entities.add_row(
            str(item.get("entity_id", "")),
            str(item.get("entity_type", "")),
            str(item.get("resolved_name", "")),
            str(item.get("status", "")),
        )

    console.print(entities)

    if postgres.get("ready"):
        schema = Table(title="PostgreSQL projection schema")
        for column in ["Table", "Column", "Type", "Nullable", "Default"]:
            schema.add_column(column)

        for table_name, columns in postgres.get("schema", {}).items():
            for column in columns:
                schema.add_row(
                    table_name,
                    str(column["column"]),
                    str(column["type"]),
                    str(column["nullable"]),
                    str(column["default"] or ""),
                )

        console.print(schema)

        counts = Table(title="Current DWH counts (read-only)")
        counts.add_column("Table")
        counts.add_column("Rows")

        for key, value in postgres.get("counts", {}).items():
            counts.add_row(key, str(value))

        console.print(counts)
    else:
        console.print(
            "[yellow]PostgreSQL preflight error:[/yellow] "
            + str(postgres.get("error"))
        )

    if not graph.get("ready"):
        console.print(
            "[yellow]Graph preflight error:[/yellow] "
            + str(graph.get("error"))
        )
