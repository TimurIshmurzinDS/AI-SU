from __future__ import annotations

from rich.console import Console
from rich.table import Table

from src.web_projection.service import (
    WebProjectionService,
)


console = Console()


def run(
    *,
    apply: bool,
):
    result, path = (
        WebProjectionService()
        .run(
            apply=apply
        )
    )

    dwh = result[
        "dwh"
    ]

    graph = result[
        "graph"
    ]

    summary = Table(
        title=(
            "V13.4 Web Projection "
            + result[
                "mode"
            ]
        )
    )

    summary.add_column(
        "Property"
    )

    summary.add_column(
        "Value"
    )

    values = {
        "mode":
        result[
            "mode"
        ],

        "sources_inserted":
        dwh[
            "sources_inserted"
        ],

        "sources_reused":
        dwh[
            "sources_reused"
        ],

        "documents_inserted":
        dwh[
            "documents_inserted"
        ],

        "documents_reused":
        dwh[
            "documents_reused"
        ],

        "entities_inserted":
        dwh[
            "entities_inserted"
        ],

        "entities_reused":
        dwh[
            "entities_reused"
        ],

        "parameters_inserted":
        dwh[
            "parameters_inserted"
        ],

        "parameters_reused":
        dwh[
            "parameters_reused"
        ],

        "observations_inserted":
        dwh[
            "observations_inserted"
        ],

        "observations_reused":
        dwh[
            "observations_reused"
        ],

        "provenance_inserted":
        dwh[
            "provenance_inserted"
        ],

        "provenance_reused":
        dwh[
            "provenance_reused"
        ],

        "metadata_skipped":
        dwh[
            "metadata_skipped"
        ],

        "graph_entities":
        graph[
            "entities"
        ],

        "graph_relations":
        graph[
            "relations"
        ],

        "graph_triples_exported":
        graph[
            "triples"
        ],

        "graph_loaded":
        graph[
            "loaded"
        ],

        "web_graph_triples":
        graph.get(
            "repository_graph_triples"
        ),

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

    counts = Table(
        title="DWH counts"
    )

    counts.add_column(
        "Table"
    )

    counts.add_column(
        "Before"
    )

    counts.add_column(
        "After"
    )

    before = result[
        "dwh_before"
    ]

    after = result[
        "dwh_after"
    ]

    for table_name in before:
        counts.add_row(
            table_name,
            str(
                before[
                    table_name
                ]
            ),
            str(
                after[
                    table_name
                ]
            ),
        )

    console.print(
        counts
    )

    if result[
        "skipped"
    ]:
        skipped = Table(
            title="Skipped facts"
        )

        skipped.add_column(
            "Subject"
        )

        skipped.add_column(
            "Parameter"
        )

        skipped.add_column(
            "Reason"
        )

        for item in result[
            "skipped"
        ]:
            skipped.add_row(
                str(
                    item.get(
                        "subject_name",
                        ""
                    )
                ),
                str(
                    item.get(
                        "parameter",
                        ""
                    )
                ),
                str(
                    item.get(
                        "skip_reason",
                        ""
                    )
                ),
            )

        console.print(
            skipped
        )
