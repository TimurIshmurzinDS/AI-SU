from collections import Counter

from rich.console import Console
from rich.table import Table

from src.extraction.evidence_store import EvidenceStore


console = Console()


def inspect_evidence(
    asset_id: str,
    *,
    kind: str | None = None,
    limit: int = 20,
):
    store = EvidenceStore()
    units = store.load(asset_id)

    counts = Counter(
        unit.kind
        for unit in units
    )

    summary = Table(
        title="Evidence summary"
    )

    summary.add_column(
        "Kind"
    )
    summary.add_column(
        "Count"
    )

    for evidence_kind, count in sorted(
        counts.items()
    ):
        summary.add_row(
            evidence_kind,
            str(count),
        )

    summary.add_row(
        "TOTAL",
        str(len(units)),
    )

    console.print(summary)

    filtered = [
        unit
        for unit in units
        if (
            kind is None
            or unit.kind == kind
        )
    ]

    preview = Table(
        title="Evidence preview"
    )

    preview.add_column("Kind")
    preview.add_column("Page")
    preview.add_column("Sheet")
    preview.add_column("Row")
    preview.add_column("Text")

    for unit in filtered[:limit]:
        locator = unit.locator

        preview.add_row(
            unit.kind,
            str(
                locator.page
                if locator
                and locator.page
                is not None
                else ""
            ),
            str(
                locator.sheet
                if locator
                and locator.sheet
                else ""
            ),
            str(
                locator.row
                if locator
                and locator.row
                is not None
                else ""
            ),
            str(
                unit.text
                or unit.content
            )[:500],
        )

    console.print(preview)
