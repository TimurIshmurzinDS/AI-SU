"""Safe orchestration commands for national Kazakhstan water publications."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import typer

from src.audit.kazakhstan_water_coverage import build_coverage_report
from src.dwh.hydrography import (
    load_hydrography_publication,
    prepare_hydrography_publication,
)
from src.graph.hydro_topology_projection import project_hydro_topology
from src.scope.hydro_scope import is_kazakhstan_hydropower_row


DEFAULT_SNAPSHOT = Path("storage/publications/kazakhstan_water/national_snapshot.json")
DEFAULT_AUDIT = Path("storage/audit/kazakhstan_water_coverage.json")
DEFAULT_GRAPH_ROOT = Path("storage/graph/export/kazakhstan_water")


def _canonical_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")


def _read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError("National water publication input is unavailable or invalid") from exc
    if not isinstance(payload, dict):
        raise ValueError("National water publication input must be a JSON object")
    return payload


def build_national_water_snapshot(
    source_path: Path,
    *,
    output_path: Path = DEFAULT_SNAPSHOT,
    apply: bool = False,
) -> dict[str, Any]:
    """Validate and fingerprint a complete snapshot; write only with --apply."""

    source = _read_json(Path(source_path))
    hydropower_rows = source.get("hydropower_rows") or []
    outside_scope = [
        row
        for row in hydropower_rows
        if not isinstance(row, dict) or not is_kazakhstan_hydropower_row(row)
    ]
    if outside_scope:
        raise ValueError(
            f"{len(outside_scope)} hydropower row(s) are outside Kazakhstan national scope"
        )
    prepared = prepare_hydrography_publication(source)
    checksum = hashlib.sha256(_canonical_bytes(source)).hexdigest()
    snapshot_id = f"kzwater_{checksum[:24]}"
    snapshot = {
        **source,
        "snapshot_id": snapshot_id,
        "snapshot_checksum": checksum,
        "snapshot_schema_version": "kz-water-snapshot-v1",
    }
    if apply:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(snapshot, ensure_ascii=False, indent=2, default=str) + "\n",
            encoding="utf-8",
        )
    return {
        "mode": "APPLY" if apply else "DRY_RUN",
        "snapshot_id": snapshot_id,
        "snapshot_checksum": checksum,
        "output_path": str(output_path),
        "basin_count": len(prepared.basins),
        "reference_feature_count": len(prepared.reference_features),
        "reach_edge_count": len(prepared.reach_edges),
    }


class _SnapshotGraphStore:
    def __init__(self, output_root: Path):
        self.output_root = Path(output_root)

    def save(self, *, semantic_triples: set[str], provenance_triples: set[str]) -> None:
        self.output_root.mkdir(parents=True, exist_ok=True)
        for filename, triples in (
            ("semantic.nt", semantic_triples),
            ("provenance.nt", provenance_triples),
        ):
            path = self.output_root / filename
            path.write_text(
                "\n".join(sorted(triples)) + ("\n" if triples else ""),
                encoding="utf-8",
            )


def _projection_rows(prepared) -> list[dict[str, Any]]:
    rows = []
    basins_by_feature: dict[str, list[str]] = {}
    for link in prepared.feature_basins:
        basins_by_feature.setdefault(link["reference_feature_id"], []).append(link["basin_id"])
    for feature in prepared.reference_features:
        rows.append({
            **feature,
            "row_type": "REFERENCE_FEATURE",
            "basin_ids": sorted(basins_by_feature.get(feature["reference_feature_id"], [])),
        })
    rows.extend({**edge, "row_type": "REACH_EDGE"} for edge in prepared.reach_edges)
    rows.extend({**link, "row_type": "ENTITY_RELATION"} for link in prepared.feature_entities)
    return rows


def publish_national_water_snapshot(
    snapshot_path: Path,
    *,
    apply: bool = False,
    graph_output_root: Path = DEFAULT_GRAPH_ROOT,
) -> dict[str, Any]:
    """Prepare DWH/KG publication and mutate external stores only with --apply."""

    snapshot = _read_json(Path(snapshot_path))
    expected = str(snapshot.get("snapshot_checksum") or "")
    source_payload = {
        key: value
        for key, value in snapshot.items()
        if key not in {"snapshot_id", "snapshot_checksum", "snapshot_schema_version"}
    }
    actual = hashlib.sha256(_canonical_bytes(source_payload)).hexdigest()
    if not expected or expected != actual:
        raise ValueError("Snapshot checksum does not match its publication payload")
    prepared = prepare_hydrography_publication(source_payload)
    graph_counts = project_hydro_topology(_projection_rows(prepared), store=None)
    dwh_counts = {
        "basins": len(prepared.basins),
        "reference_features": len(prepared.reference_features),
        "feature_basin_links": len(prepared.feature_basins),
        "feature_entity_links": len(prepared.feature_entities),
        "reach_edges": len(prepared.reach_edges),
        "unresolved_features": sum(
            feature["identity_status"] == "UNRESOLVED"
            for feature in prepared.reference_features
        ),
    }
    if apply:
        dwh_counts = load_hydrography_publication(source_payload)
        graph_counts = project_hydro_topology(
            _projection_rows(prepared),
            store=_SnapshotGraphStore(graph_output_root),
        )
    return {
        "mode": "APPLY" if apply else "DRY_RUN",
        "snapshot_id": snapshot.get("snapshot_id"),
        "snapshot_checksum": actual,
        "dwh": dwh_counts,
        "graph": graph_counts,
        "graph_output_root": str(graph_output_root),
    }


def coverage_from_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    prepared = prepare_hydrography_publication(snapshot)
    canonical = [
        {
            "entity_id": link["entity_id"],
            "basin_ids": [
                basin["basin_id"]
                for basin in prepared.feature_basins
                if basin["reference_feature_id"] == link["reference_feature_id"]
            ],
        }
        for link in prepared.feature_entities
    ]
    references = [
        {
            "reference_feature_id": feature["reference_feature_id"],
            "basin_ids": [
                basin["basin_id"]
                for basin in prepared.feature_basins
                if basin["reference_feature_id"] == feature["reference_feature_id"]
            ],
        }
        for feature in prepared.reference_features
    ]
    unresolved = [
        {**feature, "blocker": "IDENTITY_UNRESOLVED"}
        for feature in references
        if not any(
            link["reference_feature_id"] == feature["reference_feature_id"]
            for link in prepared.feature_entities
        )
    ]
    topology = [
        {
            **edge,
            "basin_ids": sorted({
                basin["basin_id"]
                for basin in prepared.feature_basins
                if basin["reference_feature_id"]
                in {
                    edge["upstream_reference_feature_id"],
                    edge["downstream_reference_feature_id"],
                }
            }),
        }
        for edge in prepared.reach_edges
    ]
    return build_coverage_report(
        reference_features=references,
        canonical_entities=canonical,
        observations=snapshot.get("observations") or (),
        topology_relations=topology,
        unresolved_records=unresolved,
    )


def register_kazakhstan_water_commands(app: typer.Typer) -> None:
    @app.command("kz-water-build")
    def kz_water_build(
        source: Path = typer.Option(..., "--source", exists=True, dir_okay=False),
        output: Path = typer.Option(DEFAULT_SNAPSHOT, "--output"),
        apply: bool = typer.Option(False, "--apply", help="Write the validated snapshot."),
    ):
        typer.echo(json.dumps(
            build_national_water_snapshot(source, output_path=output, apply=apply),
            ensure_ascii=False,
            indent=2,
        ))

    @app.command("kz-water-publish")
    def kz_water_publish(
        snapshot: Path = typer.Option(..., "--snapshot", exists=True, dir_okay=False),
        graph_output: Path = typer.Option(DEFAULT_GRAPH_ROOT, "--graph-output"),
        apply: bool = typer.Option(False, "--apply", help="Load DWH and write KG artifacts."),
    ):
        typer.echo(json.dumps(
            publish_national_water_snapshot(
                snapshot,
                apply=apply,
                graph_output_root=graph_output,
            ),
            ensure_ascii=False,
            indent=2,
        ))

    @app.command("kz-water-audit")
    def kz_water_audit(
        snapshot: Path = typer.Option(..., "--snapshot", exists=True, dir_okay=False),
        output: Path = typer.Option(DEFAULT_AUDIT, "--output"),
        apply: bool = typer.Option(False, "--apply", help="Write the audit JSON."),
    ):
        payload = _read_json(snapshot)
        source_payload = {
            key: value
            for key, value in payload.items()
            if not key.startswith("snapshot_")
        }
        report = coverage_from_snapshot(source_payload)
        if apply:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        typer.echo(json.dumps({
            "mode": "APPLY" if apply else "DRY_RUN",
            "snapshot_id": payload.get("snapshot_id"),
            "snapshot_checksum": payload.get("snapshot_checksum"),
            "output": str(output),
            "coverage": report,
        }, ensure_ascii=False, indent=2))
