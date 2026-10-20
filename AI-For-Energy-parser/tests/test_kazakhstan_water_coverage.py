import json
from pathlib import Path

import pytest

from src.audit.kazakhstan_water_coverage import build_coverage_report
from src.cli_kazakhstan_water import build_national_water_snapshot
from src.scope.hydro_scope import BASIN_IDS


def test_empty_sources_keep_all_eight_basins_and_never_fabricate_counts():
    report = build_coverage_report()

    assert set(report["basins"]) == set(BASIN_IDS)
    assert report["totals"] == {
        "reference_features": 0,
        "canonical_entities": 0,
        "observation_linked_objects": 0,
        "topology_linked_objects": 0,
        "unresolved_records": 0,
    }
    assert all(all(value == 0 for value in row.values()) for row in report["basins"].values())
    assert report["coverage_status"] == "EMPTY"


def test_coverage_separates_reference_canonical_observation_topology_and_unresolved():
    report = build_coverage_report(
        reference_features=[
            {"reference_feature_id": "reach-1", "basin_ids": ["IRTYSH"]},
            {"reference_feature_id": "reach-2", "basin_ids": ["IRTYSH", "ISHIM"]},
        ],
        canonical_entities=[
            {"entity_id": "river-1", "basin_ids": ["IRTYSH"]},
        ],
        observations=[
            {"entity_id": "station-1", "basin_id": "IRTYSH"},
            {"entity_id": "station-1", "basin_id": "IRTYSH"},
        ],
        topology_relations=[
            {"subject_id": "reach-1", "object_id": "reach-2", "basin_ids": ["IRTYSH"]},
        ],
        unresolved_records=[
            {"record_id": "reach-2", "basin_ids": ["IRTYSH", "ISHIM"], "blocker": "IDENTITY_UNRESOLVED"},
            {"record_id": "unknown", "blocker": "BASIN_UNRESOLVED"},
        ],
    )

    assert report["basins"]["IRTYSH"] == {
        "reference_features": 2,
        "canonical_entities": 1,
        "observation_linked_objects": 1,
        "topology_linked_objects": 2,
        "unresolved_records": 1,
    }
    assert report["basins"]["ISHIM"]["reference_features"] == 1
    assert report["totals"]["unresolved_records"] == 2
    assert report["unassigned_unresolved_records"] == 1
    assert report["unresolved_by_blocker"] == {
        "BASIN_UNRESOLVED": 1,
        "IDENTITY_UNRESOLVED": 1,
    }


def snapshot_payload():
    return {
        "publication_id": "kz-water-v1",
        "source_asset_id": "hydrorivers-kz",
        "source_checksum": "a" * 64,
        "source_version": "v1",
        "review_status": "VALIDATED",
        "basins": [{
            "type": "Feature",
            "properties": {
                "basin_id": basin_id,
                "name": basin_id,
                "aliases": [basin_id],
                "source_locator": basin_id,
            },
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[70, 45], [71, 45], [71, 46], [70, 46], [70, 45]]],
            },
        } for basin_id in sorted(BASIN_IDS)],
        "reaches": [],
        "edges": [],
    }


def test_build_snapshot_is_dry_run_by_default_and_apply_writes_checksum(tmp_path):
    source = tmp_path / "source.json"
    output = tmp_path / "snapshot.json"
    source.write_text(json.dumps(snapshot_payload()), encoding="utf-8")

    dry_run = build_national_water_snapshot(source, output_path=output, apply=False)

    assert dry_run["mode"] == "DRY_RUN"
    assert dry_run["snapshot_id"].startswith("kzwater_")
    assert len(dry_run["snapshot_checksum"]) == 64
    assert not output.exists()

    applied = build_national_water_snapshot(source, output_path=output, apply=True)
    written = json.loads(output.read_text(encoding="utf-8"))

    assert applied["mode"] == "APPLY"
    assert written["snapshot_id"] == dry_run["snapshot_id"]
    assert written["snapshot_checksum"] == dry_run["snapshot_checksum"]


def test_build_snapshot_uses_national_hydropower_scope_not_legacy_three_regions(tmp_path):
    payload = snapshot_payload()
    payload["hydropower_rows"] = [{
        "Country/area": "Kyrgyzstan",
        "Type": "Hydropower",
        "Plant / Project name": "Foreign HPP",
    }]
    source = tmp_path / "source.json"
    source.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="outside Kazakhstan national scope"):
        build_national_water_snapshot(source, output_path=tmp_path / "out.json")


def test_cli_registers_national_commands_and_apply_guard():
    root = Path(__file__).resolve().parents[1]
    cli = (root / "src" / "cli.py").read_text(encoding="utf-8")
    module = (root / "src" / "cli_kazakhstan_water.py").read_text(encoding="utf-8")

    for command in ("kz-water-build", "kz-water-publish", "kz-water-audit"):
        assert command in module
    assert "register_kazakhstan_water_commands(app)" in cli
    assert module.count('"--apply"') >= 3
