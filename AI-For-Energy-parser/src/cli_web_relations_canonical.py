from rich.console import Console
from rich.table import Table

from src.web_relations.canonical_service import (
    WebCanonicalRelationService,
)


console = Console()


def run(
    *,
    apply: bool,
    offline: bool = False,
):
    result, path = (
        WebCanonicalRelationService()
        .run(
            apply=apply, offline=offline
        )
    )

    summary = result[
        "summary"
    ]

    table = Table(
        title=(
            "V13.6B Canonical Relations + Assertions "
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

        "validated_candidates":
        result[
            "candidate_counts"
        ][
            "validated"
        ],

        "eligible":
        summary[
            "eligible"
        ],

        "relations_before":
        result[
            "before"
        ][
            "relations"
        ],

        "relations_inserted":
        summary[
            "relations_inserted"
        ],

        "relations_reused":
        summary[
            "relations_reused"
        ],

        "relations_after":
        result[
            "after"
        ][
            "relations"
        ],

        "assertions_before":
        result[
            "before"
        ][
            "assertions"
        ],

        "assertions_inserted":
        summary[
            "assertions_inserted"
        ],

        "assertions_reused":
        summary[
            "assertions_reused"
        ],

        "assertions_after":
        result[
            "after"
        ][
            "assertions"
        ],

        "review_skipped":
        summary[
            "review_skipped"
        ],

        "rejected_skipped":
        summary[
            "rejected_skipped"
        ],

        "graphdb_written":
        result[
            "graphdb_written"
        ],

        "saved":
        str(
            path
        ),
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

    relations = Table(
        title="Canonical web relations"
    )

    for column in [
        "Relation ID",
        "Subject ID",
        "Predicate",
        "Object ID",
        "Assertion ID",
        "Confidence",
    ]:
        relations.add_column(
            column
        )

    for item in result[
        "built"
    ]:
        relation = item[
            "relation"
        ]

        assertion = item[
            "assertion"
        ]

        relations.add_row(
            relation.relation_id,
            relation.subject_entity_id,
            relation.predicate,
            relation.object_entity_id,
            assertion.assertion_id,
            str(
                assertion.confidence
            ),
        )

    console.print(
        relations
    )

    if apply:
        console.print(
            "[green]Canonical relation/assertion files updated.[/green]"
        )

        if any(
            result[
                "backups"
            ].values()
        ):
            console.print(
                "Backups: "
                + str(
                    result[
                        "backups"
                    ]
                )
            )
