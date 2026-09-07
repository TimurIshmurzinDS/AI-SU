from rich.console import Console
from rich.table import Table

from src.web_relations.reconcile_store import (
    reconcile,
)


console = Console()


def run(
    *,
    apply: bool,
):
    result = reconcile(
        apply=apply
    )

    table = Table(
        title=(
            "V13.6B.1 Relation Store Reconciliation "
            + result[
                "mode"
            ]
        )
    )

    table.add_column(
        "Property"
    )

    table.add_column(
        "Value"
    )

    values = {
        "mode":
        result[
            "mode"
        ],

        "semantic_relations_before":
        result[
            "semantic_before"
        ][
            "relations"
        ],

        "semantic_assertions_before":
        result[
            "semantic_before"
        ][
            "assertions"
        ],

        "root_relations_before":
        result[
            "root_before"
        ][
            "relations"
        ],

        "root_assertions_before":
        result[
            "root_before"
        ][
            "assertions"
        ],

        "relations_merged":
        result[
            "merge"
        ][
            "relations_inserted"
        ],

        "assertions_merged":
        result[
            "merge"
        ][
            "assertions_inserted"
        ],

        "semantic_relations_after":
        result[
            "semantic_after"
        ][
            "relations"
        ],

        "semantic_assertions_after":
        result[
            "semantic_after"
        ][
            "assertions"
        ],

        "root_files_deleted":
        result[
            "root_files_deleted"
        ],
    }

    for key, value in values.items():
        table.add_row(
            str(
                key
            ),
            str(
                value
            ),
        )

    console.print(
        table
    )

    if apply:
        console.print(
            "[green]Semantic canonical relation store reconciled.[/green]"
        )

        console.print(
            "Backups: "
            + str(
                result[
                    "backups"
                ]
            )
        )
