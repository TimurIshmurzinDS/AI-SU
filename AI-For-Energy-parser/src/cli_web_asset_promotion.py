from rich.console import Console
from rich.table import Table

from src.web_assets.promotion import (
    WebAssetPromotionService,
)


console = Console()


def run_web_asset_promotion(
    *,
    apply: bool = False,
    source_name: str | None = None,
):
    result = (
        WebAssetPromotionService()
        .promote(
            apply=apply,
            source_name=source_name,
        )
    )

    table = Table(
        title=(
            "V13.9A Web Asset Promotion "
            + result["mode"]
        )
    )

    table.add_column("Status")
    table.add_column("Source")
    table.add_column("Web Asset")
    table.add_column("Generic Asset")
    table.add_column("SHA256")
    table.add_column("Path")

    for row in result["rows"]:
        table.add_row(
            str(row.get("status") or ""),
            str(row.get("source_name") or ""),
            str(row.get("web_asset_id") or ""),
            str(row.get("generic_asset_id") or ""),
            str(row.get("sha256") or "")[:16],
            str(row.get("local_path") or ""),
        )

    console.print(table)

    summary = Table(title="Promotion summary")
    summary.add_column("Property")
    summary.add_column("Value")

    for key, value in result.items():
        if key == "rows":
            continue
        summary.add_row(str(key), str(value))

    console.print(summary)

    return result
