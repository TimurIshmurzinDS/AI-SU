from __future__ import annotations

from rich.console import Console
from rich.table import Table

from src.web_pipeline.global_service import (
    WebGlobalEntityIntegrationService,
)


console = Console()


def resolve(
    source: str,
    *,
    apply: bool,
):
    output, path = (
        WebGlobalEntityIntegrationService()
        .resolve(
            source,
            apply=apply,
        )
    )

    entities = output[
        "entities"
    ]

    counts = {}

    for item in entities:
        status = item[
            "status"
        ]

        counts[
            status
        ] = (
            counts.get(
                status,
                0,
            )
            + 1
        )

    summary = Table(
        title=(
            "Web -> Global Entity Registry"
            + (
                " (APPLY)"
                if apply
                else " (PREVIEW)"
            )
        )
    )

    summary.add_column(
        "Property"
    )

    summary.add_column(
        "Value"
    )

    values = {
        "source":
        source,

        "entities":
        len(
            entities
        ),

        "reused":
        counts.get(
            "REUSED",
            0,
        ),

        "would_create":
        counts.get(
            "WOULD_CREATE",
            0,
        ),

        "created":
        counts.get(
            "CREATED",
            0,
        ),

        "canonical_facts":
        len(
            output[
                "canonical_facts"
            ]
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

    table = Table(
        title="Entity resolutions"
    )

    for column in [
        "Status",
        "Type",
        "Requested",
        "Resolved",
        "Matched by",
        "Global entity_id",
    ]:
        table.add_column(
            column
        )

    for item in entities:
        table.add_row(
            item[
                "status"
            ],
            item[
                "entity_type"
            ],
            item[
                "requested_name"
            ],
            item[
                "resolved_name"
            ],
            str(
                item[
                    "matched_by"
                ]
                or ""
            ),
            item[
                "entity_id"
            ],
        )

    console.print(
        table
    )


def inspect(
    source: str,
):
    output, _path = (
        WebGlobalEntityIntegrationService()
        .resolve(
            source,
            apply=False,
        )
    )

    table = Table(
        title="Web canonical facts with global entity identity"
    )

    for column in [
        "Global entity_id",
        "Subject",
        "Parameter",
        "Value",
        "Unit",
        "Resolution",
    ]:
        table.add_column(
            column
        )

    for item in (
        output[
            "canonical_facts"
        ]
    ):
        value = (
            item.get(
                "value"
            )
            if item.get(
                "value"
            )
            is not None
            else (
                item.get(
                    "value_text"
                )
                or ""
            )
        )

        table.add_row(
            item[
                "global_entity_id"
            ],
            item[
                "resolved_canonical_name"
            ],
            item[
                "parameter"
            ],
            str(
                value
            ),
            str(
                item.get(
                    "unit"
                )
                or ""
            ),
            item[
                "entity_resolution_status"
            ],
        )

    console.print(
        table
    )
