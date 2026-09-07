from __future__ import annotations

from rich.console import Console
from rich.table import Table

from src.web_refresh.service import (
    WebRefreshService,
)


console = Console()


def refresh(
    *,
    apply: bool,
    fetch_snapshots: bool,
):
    result, path = (
        WebRefreshService()
        .run(
            apply=apply,
            fetch_snapshots=fetch_snapshots,
        )
    )

    table = Table(
        title=(
            "V13.5 Web Incremental Refresh "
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

        "snapshots":
        len(
            result[
                "snapshots"
            ]
        ),

        "snapshots_changed":
        sum(
            1
            for item
            in result[
                "snapshots"
            ]
            if item[
                "changed"
            ]
        ),

        "facts_seen":
        result[
            "facts_seen"
        ],

        "new":
        result[
            "event_counts"
        ].get(
            "NEW",
            0,
        ),

        "unchanged":
        result[
            "event_counts"
        ].get(
            "UNCHANGED",
            0,
        ),

        "changed":
        result[
            "event_counts"
        ].get(
            "CHANGED",
            0,
        ),

        "missing":
        result[
            "event_counts"
        ].get(
            "MISSING",
            0,
        ),

        "state_facts":
        result[
            "state_facts"
        ],

        "state_written":
        result[
            "state_written"
        ],

        "saved":
        str(
            path
        ),
    }

    for key, value in (
        values.items()
    ):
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

    snapshots = Table(
        title="Bronze web snapshots"
    )

    for column in [
        "Source",
        "Changed",
        "SHA256",
        "Bytes",
        "Path",
    ]:
        snapshots.add_column(
            column
        )

    for item in (
        result[
            "snapshots"
        ]
    ):
        snapshots.add_row(
            item[
                "source_name"
            ],
            str(
                item[
                    "changed"
                ]
            ),
            item[
                "sha256"
            ][
                :16
            ],
            str(
                item[
                    "bytes"
                ]
            ),
            item[
                "path"
            ],
        )

    console.print(
        snapshots
    )

    if result[
        "events"
    ]:
        events = Table(
            title="Fact change events"
        )

        for column in [
            "Event",
            "Source",
            "Parameter",
            "Old",
            "New",
        ]:
            events.add_column(
                column
            )

        for item in (
            result[
                "events"
            ]
        ):
            events.add_row(
                str(
                    item.get(
                        "event",
                        ""
                    )
                ),
                str(
                    item.get(
                        "source_name",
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
                        "old_value",
                        ""
                    )
                ),
                str(
                    item.get(
                        "new_value",
                        ""
                    )
                ),
            )

        console.print(
            events
        )


def inspect_state():
    state = (
        WebRefreshService()
        .inspect_state()
    )

    table = Table(
        title="Web fact freshness state"
    )

    for column in [
        "Status",
        "Version",
        "Subject",
        "Parameter",
        "Value",
        "Source",
        "Last seen",
    ]:
        table.add_column(
            column
        )

    facts = (
        state.get(
            "facts",
            {}
        )
    )

    for item in facts.values():
        value = (
            item.get(
                "value"
            )
            if item.get(
                "value"
            )
            is not None
            else item.get(
                "value_text"
            )
        )

        table.add_row(
            str(
                item.get(
                    "status",
                    ""
                )
            ),
            str(
                item.get(
                    "version",
                    ""
                )
            ),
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
                value
            ),
            str(
                item.get(
                    "source_name",
                    ""
                )
            ),
            str(
                item.get(
                    "last_seen_at",
                    ""
                )
            ),
        )

    console.print(
        table
    )
