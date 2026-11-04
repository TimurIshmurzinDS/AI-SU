import numpy as np
import json
import zipfile

from backend.eo.scene_spectral_replay import summarize_scene_pixels
from scripts.audit_delta_scene_replay import _effective_offset_from_probe, audit_scene_spectral_replay
from tests.test_delta_temporal_mask_audit import JOB, _archive


def test_swir_offset_is_derived_from_verified_same_grid_dn_translation():
    probe = {"difference_dn": 1000, "calibration_unclipped_pixels": 64,
             "grid": {"width": 100, "height": 100, "crs": "EPSG:32643"},
             "samples": [{"original_dn": 4000, "cog_dn": 3000},
                         {"original_dn": 5000, "cog_dn": 4000},
                         {"original_dn": 6000, "cog_dn": 5000}]}
    assert _effective_offset_from_probe(.0001, -.1, probe) == 0.0


def test_swir_offset_rejects_missing_or_unsupported_translation_evidence():
    import pytest
    with pytest.raises(ValueError, match="SCENE_REPLAY_B11_CALIBRATION_UNVERIFIED"):
        _effective_offset_from_probe(.0001, -.1, {"difference_dn": 400})


def test_missing_swir_does_not_turn_valid_ndwi_replay_into_a_mismatch():
    result = summarize_scene_pixels(
        archived_classification=np.array([[2]], dtype=np.uint8),
        source_indices=np.array([[1]], dtype=np.uint16), selected_source_index=1,
        green_reflectance=np.array([[.3]], dtype=np.float32),
        nir_reflectance=np.array([[.1]], dtype=np.float32),
        swir_reflectance=np.array([[0]], dtype=np.float32),
        scl=np.array([[6]], dtype=np.uint8), valid=np.array([[True]]),
        swir_valid=np.array([[False]]),
    )
    assert result["ndwi_replay_mismatch_pixels"] == 0
    assert result["ndwi_water_mndwi_unknown_pixels"] == 1


def test_scene_pixel_summary_detects_mask_mismatch_and_reports_swir_agreement():
    archived = np.array([[2, 2, 2], [1, 2, 2]], dtype=np.uint8)
    source_index = np.array([[7, 7, 7], [7, 8, 7]], dtype=np.uint16)
    green = np.array([[0.3, 0.4, 0.5], [0.1, 0.2, 0.6]], dtype=np.float32)
    nir = np.array([[0.1, 0.1, 0.6], [0.2, 0.1, 0.2]], dtype=np.float32)
    swir = np.array([[0.1, 0.3, 0.6], [0.4, 0.05, 0.2]], dtype=np.float32)
    scl = np.array([[5, 6, 7], [5, 6, 5]], dtype=np.uint8)
    valid = np.ones((2, 3), dtype=bool)
    comparator_2024 = np.ones((2, 3), dtype=np.uint8)
    comparator_2026 = np.ones((2, 3), dtype=np.uint8)

    result = summarize_scene_pixels(
        archived_classification=archived,
        source_indices=source_index,
        selected_source_index=7,
        green_reflectance=green,
        nir_reflectance=nir,
        swir_reflectance=swir,
        scl=scl,
        valid=valid,
        comparator_2024=comparator_2024,
        comparator_2026=comparator_2026,
    )

    assert result["selected_pixels"] == 5
    assert result["selected_water_pixels"] == 4
    assert result["ndwi_replay_mismatch_pixels"] == 1
    assert result["ndwi_water_mndwi_positive_pixels"] == 3
    assert result["ndwi_water_mndwi_nonpositive_pixels"] == 1
    assert result["cross_year_water_only_selected_pixels"] == 4
    assert result["cross_year_water_only_mndwi_positive_pixels"] == 3
    assert result["selected_water_pixels_by_scl"] == {"5": 2, "6": 1, "7": 1}


def test_scene_pixel_summary_counts_unavailable_source_pixels_as_mismatch():
    result = summarize_scene_pixels(
        archived_classification=np.array([[2, 2]], dtype=np.uint8),
        source_indices=np.array([[9, 9]], dtype=np.uint16),
        selected_source_index=9,
        green_reflectance=np.array([[0.3, 0.3]], dtype=np.float32),
        nir_reflectance=np.array([[0.1, 0.1]], dtype=np.float32),
        swir_reflectance=np.array([[0.1, 0.1]], dtype=np.float32),
        scl=np.array([[6, 6]], dtype=np.uint8),
        valid=np.array([[True, False]]),
    )

    assert result["selected_pixels"] == 2
    assert result["selected_valid_pixels"] == 1
    assert result["ndwi_replay_mismatch_pixels"] == 1
    assert result["ndwi_water_mndwi_unknown_pixels"] == 1


def test_archive_scene_replay_uses_exact_source_mapping_and_comparator_masks(tmp_path):
    original = _archive(tmp_path)
    replay_archive = tmp_path / "spectral-replay.zip"
    catalogue = {
        "scenes": [{
            "scene_id": "scene-2025",
            "metadata_sha256": "b" * 64,
            "acquisition_datetime": "2025-03-18T00:00:00Z",
            "raw_metadata": {"id": "scene-2025"},
        }]
    }
    with zipfile.ZipFile(original) as src, zipfile.ZipFile(replay_archive, "w") as dst:
        for member in src.infolist():
            dst.writestr(member, src.read(member.filename))
        main_tile = next(name for name in src.namelist()
                         if name.endswith("/months/2025-03/tile-test.tif"))
        dst.writestr(main_tile.removesuffix(".tif") + ".target.tif", src.read(main_tile))
        dst.writestr(f"archive/{JOB}/months/2025-03/catalogue.json", json.dumps(catalogue))

    spectral = {
        "green": np.array([[0.3, 0.4], [0.1, 0.0]], dtype=np.float32),
        "nir": np.array([[0.1, 0.1], [0.2, 0.0]], dtype=np.float32),
        "swir_reflectance": np.array([[0.2, 0.1], [0.5, 0.0]], dtype=np.float32),
        "scl": np.array([[6, 5], [5, 0]], dtype=np.uint8),
        "valid": np.array([[True, True], [True, False]]),
    }

    result = audit_scene_spectral_replay(
        replay_archive,
        JOB,
        "2025-03",
        "scene-2025",
        spectral_reader=lambda scene, tile, calibration: spectral,
        radiometry_verifier=lambda scene: {"b11_effective_offset": 0.0, "test_evidence": True},
    )

    assert result["status"] == "PASS"
    assert result["scene_id"] == "scene-2025"
    assert result["tiles_with_scene"] == 1
    assert result["replay"]["selected_pixels"] == 3
    assert result["replay"]["ndwi_replay_mismatch_pixels"] == 0
    assert result["replay"]["cross_year_water_only_selected_pixels"] == 1
    assert result["replay"]["cross_year_water_only_mndwi_positive_pixels"] == 1
