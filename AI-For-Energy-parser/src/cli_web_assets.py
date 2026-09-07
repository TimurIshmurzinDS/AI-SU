from rich.console import Console
from rich.table import Table

from src.web_assets.service import (
    WebAssetPipelineService,
)


console = Console()


def run(
    *,
    apply: bool,
    parse_assets: bool,
):
    result, path = (
        WebAssetPipelineService()
        .run(
            apply=apply,
            parse_assets=parse_assets,
        )
    )

    summary = result[
        "summary"
    ]

    table = Table(
        title=(
            "V13.7 Child Asset Pipeline "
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

        "discovered":
        summary[
            "discovered"
        ],

        "eligible":
        summary[
            "eligible"
        ],

        "rejected":
        summary[
            "rejected"
        ],

        "planned_downloads":
        summary[
            "planned_downloads"
        ],

        "downloaded":
        summary[
            "downloaded"
        ],

        "reused_url":
        summary[
            "reused_url"
        ],

        "reused_content":
        summary[
            "reused_content"
        ],

        "parsed":
        summary[
            "parsed"
        ],

        "parser_bridge_unavailable":
        summary[
            "parser_bridge_unavailable"
        ],

        "parse_failed":
        summary[
            "parse_failed"
        ],

        "zip_members_discovered":
        summary[
            "zip_members_discovered"
        ],

        "zip_members_extracted":
        summary[
            "zip_members_extracted"
        ],

        "zip_members_rejected":
        summary[
            "zip_members_rejected"
        ],

        "state_written":
        summary[
            "state_written"
        ],

        "canonical_written":
        result[
            "safety"
        ][
            "canonical_written"
        ],

        "dwh_written":
        result[
            "safety"
        ][
            "dwh_written"
        ],

        "graphdb_written":
        result[
            "safety"
        ][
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

    for source_name, source in (
        result[
            "sources"
        ].items()
    ):
        assets = Table(
            title=(
                "Assets: "
                + source_name
            )
        )

        for column in [
            "Status",
            "URL",
            "Extension",
            "Asset ID",
            "SHA256",
            "Parser",
        ]:
            assets.add_column(
                column
            )

        rows = (
            source[
                "assets"
            ]
        )

        for item in rows[
            :
            30
        ]:
            assets.add_row(
                str(
                    item.get(
                        "status",
                        ""
                    )
                ),
                str(
                    item.get(
                        "child_url",
                        ""
                    )
                )[
                    :80
                ],
                str(
                    item.get(
                        "extension",
                        ""
                    )
                ),
                str(
                    item.get(
                        "asset_id",
                        ""
                    )
                )[
                    :24
                ],
                str(
                    item.get(
                        "sha256",
                        ""
                    )
                )[
                    :16
                ],
                str(
                    item.get(
                        "parser_name",
                        ""
                    )
                ),
            )

        console.print(
            assets
        )


def inspect_state():
    state = (
        WebAssetPipelineService()
        .inspect_state()
    )

    table = Table(
        title="V13.7 Child Asset State"
    )

    for column in [
        "Status",
        "Source",
        "Filename",
        "Bytes",
        "SHA256",
        "Parser",
        "Bronze path",
    ]:
        table.add_column(
            column
        )

    for item in (
        state.get(
            "assets",
            {}
        ).values()
    ):
        table.add_row(
            str(
                item.get(
                    "status",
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
                    "filename",
                    ""
                )
            ),
            str(
                item.get(
                    "bytes",
                    ""
                )
            ),
            str(
                item.get(
                    "sha256",
                    ""
                )
            )[
                :16
            ],
            str(
                item.get(
                    "parser_name",
                    ""
                )
            ),
            str(
                item.get(
                    "bronze_path",
                    ""
                )
            ),
        )

    console.print(
        table
    )


def reconcile_state(*, apply: bool):
    from src.web_assets.reconcile import WebAssetStateReconciler
    result = WebAssetStateReconciler().reconcile(apply=apply)
    table = Table(title='V13.7.3 Web Asset State Reconciliation ' + result['mode'])
    table.add_column('Property')
    table.add_column('Value')
    for key in ['assets_total','kept','ignored_noise','active_urls_before','active_urls_after','active_urls_removed','bronze_deleted','canonical_written','dwh_written','graphdb_written','state_written','backup_path']:
        if key in result: table.add_row(key, str(result[key]))
    console.print(table)
    reasons = Table(title='Reconciliation reasons')
    reasons.add_column('Reason')
    reasons.add_column('Count')
    for reason, count in sorted(result['reasons'].items()):
        reasons.add_row(reason, str(count))
    console.print(reasons)
