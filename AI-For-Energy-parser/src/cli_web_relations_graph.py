from rich.console import Console
from rich.table import Table

from src.web_relations.graph_service import (
    WebRelationGraphService,
)


console = Console()


def run(
    *,
    apply: bool,
):
    result, path = (
        WebRelationGraphService()
        .run(
            apply=apply
        )
    )

    table = Table(
        title=(
            "V13.6C GraphDB Relation Projection "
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

        "relations":
        result[
            "relations"
        ],

        "assertions":
        result[
            "assertions"
        ],

        "relation_triples_exported":
        result[
            "relation_triples_exported"
        ],

        "assertion_triples_exported":
        result[
            "assertion_triples_exported"
        ],

        "relations_graph_before":
        result[
            "before"
        ][
            "relations_graph"
        ],

        "relations_graph_after":
        result[
            "after"
        ][
            "relations_graph"
        ],

        "assertions_graph_before":
        result[
            "before"
        ][
            "assertions_graph"
        ],

        "assertions_graph_after":
        result[
            "after"
        ][
            "assertions_graph"
        ],

        "repository_before":
        result[
            "before"
        ][
            "repository"
        ],

        "repository_after":
        result[
            "after"
        ][
            "repository"
        ],

        "loaded":
        result[
            "loaded"
        ],

        "existing_semantic_graphs_cleared":
        result[
            "existing_semantic_graphs_cleared"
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

    console.print(
        "Relations graph: "
        + result[
            "relations_graph"
        ]
    )

    console.print(
        "Assertions graph: "
        + result[
            "assertions_graph"
        ]
    )
