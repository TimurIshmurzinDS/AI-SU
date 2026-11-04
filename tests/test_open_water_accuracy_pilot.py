import json

from scripts.prepare_open_water_accuracy_pilot import prepare_pilot


def test_real_raster_pilot_keeps_blind_sheet_free_of_mapped_answers(tmp_path):
    from backend.eo import archive_jobs as jobs
    from backend.eo.test_archive_analysis import Archive, create, reader
    root = tmp_path / "archive"
    job = create(root, scope="ILI_DELTA", start="2024-05-01", end="2024-05-31")
    jobs.run_job(job, archive=Archive(), reader=reader)
    output = tmp_path / "pilot"
    result = prepare_pilot(job, output)
    assert result["status"] == "AWAITING_INDEPENDENT_LABELS"
    assert result["point_count"] == 30  # 120 m square is entirely in its 60 m edge band
    blind = (output / "blind-labels.csv").read_text(encoding="utf-8-sig")
    assert "stratum" not in blind
    assert "ndwi" not in blind.lower()
    assert "jrc" not in blind.lower()
    assert "image_scene_id" in blind
    assert "image_acquisition_datetime" in blind
    assert "open-scene" in blind
    assert "2024-05-01T06:00:00Z" in blind
    assert "image_source_state" not in blind
    assert "REFERENCE_ONLY_FALLBACK_SCENE" not in blind
    geojson = json.loads((output / "control-points.geojson").read_text())
    assert len(geojson["features"]) == 30
    assert all(f["properties"]["reference_label"] is None for f in geojson["features"])


def test_pilot_refuses_output_inside_source_archive(tmp_path):
    import pytest
    with pytest.raises(ValueError, match="WRITE"):
        prepare_pilot(tmp_path, tmp_path / "pilot")


def test_unobserved_control_points_do_not_receive_an_invented_acquisition(tmp_path):
    import csv
    from backend.eo import archive_jobs as jobs
    from backend.eo.test_archive_analysis import Archive, create, frozen_reader
    root = tmp_path / "archive"
    job = create(root, scope="ILI_DELTA", start="2024-05-01", end="2024-05-31")
    jobs.run_job(job, archive=Archive(), reader=frozen_reader)
    output = tmp_path / "pilot"
    prepare_pilot(job, output)
    with (output / "blind-labels.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 30
    assert {row["image_scene_id"] for row in rows} == {"open-scene"}
    assert {row["image_acquisition_datetime"] for row in rows} == {"2024-05-01T06:00:00Z"}
    assert "image_source_state" not in rows[0]
    assert "REFERENCE_ONLY_FALLBACK_SCENE" not in (output / "blind-labels.csv").read_text(encoding="utf-8-sig")
    assert all(not row["reference_label"] and not row["reference_date"] for row in rows)


def test_blind_export_shuffles_class_blocks_and_preserves_all_blank_rows(tmp_path):
    import csv
    from scripts.prepare_open_water_accuracy_pilot import write_blind_sheet
    rows = []
    for group in range(5):
        for index in range(30):
            rows.append({"sample_id": f"{group}-{index}", "job_id": "job", "month": "2024-05",
                "aoi_sha256": "a" * 64, "longitude": 75, "latitude": 45,
                "reference_label": None, "source_id": None, "reference_date": None,
                "reviewer": None, "confidence": None, "interpretation_method": None,
                "stratum": f"PRIVATE-{group}"})
    target = tmp_path / "blind.csv"
    write_blind_sheet(rows, target)
    first = target.read_bytes()
    write_blind_sheet(rows, target)
    assert target.read_bytes() == first
    with target.open(encoding="utf-8-sig", newline="") as stream:
        exported = list(csv.DictReader(stream))
    assert {r["sample_id"] for r in exported} == {r["sample_id"] for r in rows}
    groups = [r["sample_id"].split("-")[0] for r in exported]
    assert sum(a != b for a, b in zip(groups, groups[1:])) > 10
    assert all(r["reference_label"] == "" and "stratum" not in r for r in exported)
