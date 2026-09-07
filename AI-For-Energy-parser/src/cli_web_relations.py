from rich.console import Console
from rich.table import Table

from src.web_relations.service import (
    WebRelationCandidateService,
)


console = Console()


def run():
    candidates, counts, path = (
        WebRelationCandidateService()
        .run()
    )

    summary = Table(
        title="V13.6A Evidence-backed Relation Candidates"
    )

    summary.add_column(
        "Property"
    )

    summary.add_column(
        "Value"
    )

    values = {
        "total":
        counts[
            "total"
        ],

        "validated":
        counts[
            "validated"
        ],

        "review":
        counts[
            "review"
        ],

        "rejected":
        counts[
            "rejected"
        ],

        "graphdb_written":
        False,

        "saved":
        str(
            path
        ),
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
        title="Relation candidates"
    )

    for column in [
        "Status",
        "Source",
        "Subject",
        "Predicate",
        "Object",
        "Confidence",
        "Reasons",
    ]:
        table.add_column(
            column
        )

    for item in candidates:
        table.add_row(
            item.status,
            item.evidence.source_name,
            item.subject_name,
            item.predicate,
            item.object_name,
            str(
                item.confidence
            ),
            "; ".join(
                item.validation_reasons
            ),
        )

    console.print(
        table
    )
