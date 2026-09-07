from __future__ import annotations

from collections import Counter

from rich.console import Console
from rich.table import Table

from src.validation.service import (
    ValidationService,
)
from src.validation.store import (
    ValidationStore,
)


console = Console()


def validate_asset(
    asset_id: str,
):
    (
        items,
        outputs,
        stats,
    ) = (
        ValidationService()
        .validate_asset(
            asset_id
        )
    )

    table = Table(
        title="Validation summary"
    )

    table.add_column(
        "Property"
    )

    table.add_column(
        "Value"
    )

    rows = {
        "asset":
        asset_id,

        "total":
        len(items),

        "validated":
        stats[
            "decisions"
        ].get(
            "VALIDATED",
            0,
        ),

        "review":
        stats[
            "decisions"
        ].get(
            "REVIEW",
            0,
        ),

        "rejected":
        stats[
            "decisions"
        ].get(
            "REJECTED",
            0,
        ),

        "issues":
        stats[
            "issue_codes"
        ],

        "output":
        str(
            outputs[0]
        ),
    }

    for key, value in (
        rows.items()
    ):
        table.add_row(
            str(key),
            str(value),
        )

    console.print(
        table
    )


def validate_source(
    source_name: str,
):
    results = (
        ValidationService()
        .validate_source(
            source_name
        )
    )

    table = Table(
        title="Validated fact build"
    )

    for column in [
        "Status",
        "Region",
        "Date",
        "Total",
        "Validated",
        "Review",
        "Rejected",
        "Asset",
    ]:
        table.add_column(
            column
        )

    for item in results:
        table.add_row(
            item[
                "status"
            ],
            item[
                "region"
            ],
            item[
                "date"
            ],
            str(
                item[
                    "total"
                ]
            ),
            str(
                item[
                    "validated"
                ]
            ),
            str(
                item[
                    "review"
                ]
            ),
            str(
                item[
                    "rejected"
                ]
            ),
            item[
                "asset_id"
            ],
        )

    console.print(
        table
    )


def inspect_validated(
    asset_id: str,
    *,
    limit: int = 50,
    decision: str | None = None,
):
    items = (
        ValidationStore()
        .load(
            asset_id
        )
    )

    if decision:
        decision = (
            decision
            .strip()
            .upper()
        )

        items = [
            item
            for item
            in items
            if (
                item.decision
                == decision
            )
        ]

    counts = Counter(
        item.decision
        for item
        in items
    )

    issue_counts = Counter(
        issue.code
        for item
        in items
        for issue
        in item.issues
    )

    console.print(
        f"\n[bold]Decisions:[/bold] "
        f"{dict(counts)}"
    )

    console.print(
        f"[bold]Issues:[/bold] "
        f"{dict(issue_counts)}\n"
    )

    table = Table(
        title="Validated facts"
    )

    for column in [
        "Decision",
        "Score",
        "Domain",
        "Entity",
        "Parameter",
        "Value",
        "Unit",
        "Date",
        "Confidence",
        "Issues",
        "Evidence",
    ]:
        table.add_column(
            column
        )

    for item in (
        items[
            :limit
        ]
    ):
        fact = (
            item.candidate
        )

        table.add_row(
            item.decision,
            f"{item.validation_score:.3f}",
            fact.domain,
            str(
                fact.entity_raw
                or ""
            ),
            fact.parameter,
            str(
                item.normalized_value
            ),
            str(
                item.normalized_unit
                or ""
            ),
            str(
                fact.observation_date
                or ""
            ),
            f"{fact.confidence:.3f}",
            ",".join(
                issue.code
                for issue
                in item.issues
            ),
            str(
                len(
                    fact.evidence
                )
            ),
        )

    console.print(
        table
    )
