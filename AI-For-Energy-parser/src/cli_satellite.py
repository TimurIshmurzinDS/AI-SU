from __future__ import annotations

import json
from pathlib import Path

import typer

from src.audit.satellite_product_coverage import audit_satellite_coverage


def register_satellite_commands(app: typer.Typer) -> None:
    @app.command("satellite-coverage-audit")
    def satellite_coverage_audit_command(
        snapshot: Path = typer.Option(
            ...,
            "--snapshot",
            exists=True,
            file_okay=True,
            dir_okay=False,
            readable=True,
            help="Read-only JSON export of entities, AOIs, scenes, products, and blockers.",
        ),
        output: Path | None = typer.Option(
            None,
            "--output",
            file_okay=True,
            dir_okay=False,
            help="Optional JSON report path; stdout is always populated.",
        ),
    ) -> None:
        payload = json.loads(snapshot.read_text(encoding="utf-8"))
        required = {
            "basin_entities", "canonical_entities", "aois", "scenes", "products", "blockers"
        }
        missing = sorted(required - payload.keys())
        if missing:
            raise typer.BadParameter(f"Snapshot is missing: {', '.join(missing)}")
        report = audit_satellite_coverage(
            basin_entities=payload["basin_entities"],
            canonical_entities=payload["canonical_entities"],
            aois=payload["aois"],
            scenes=payload["scenes"],
            products=payload["products"],
            blockers=payload["blockers"],
            provider_available=bool(payload.get("provider_available", False)),
        )
        rendered = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
        if output:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(rendered + "\n", encoding="utf-8")
        typer.echo(rendered)
