import json

import pytest

from backend.eo import archive_jobs as jobs
from backend.eo.test_archive_analysis import Archive, create, reader
from scripts.export_pilot_satellite_manifest import export_manifest


def test_export_preserves_verified_measurements_without_local_paths(tmp_path):
    path = create(tmp_path, start='2024-01-10', end='2024-01-25')
    jobs.run_job(path, archive=Archive(), reader=reader)
    result = export_manifest([path])
    month = result['jobs'][0]['months'][0]
    original = jobs.load_published_result(path, verify_masks=True)['monthly'][0]
    assert month['water_area_km2'] == original['water_area_km2']
    assert month['valid_pixel_fraction'] == original['valid_pixel_fraction']
    assert month['period_start'] == '2024-01-10'
    assert month['period_end'] == '2024-01-25'
    assert month['scenes'][0]['used_in_composite'] is True
    assert result['jobs'][0]['scientific_validation'] == 'COMPUTED_UNVALIDATED'
    assert len(month['catalogue_sha256']) == 64
    encoded = json.dumps(result)
    for forbidden in ('archive_path', 'reader_windows', 'mask_tiles', 'raw_metadata', str(tmp_path)):
        assert forbidden not in encoded


def test_export_refuses_unpublished_or_corrupt_catalogue(tmp_path):
    path = create(tmp_path)
    with pytest.raises((ValueError, FileNotFoundError)):
        export_manifest([path])
    jobs.run_job(path, archive=Archive(), reader=reader)
    catalogue = path / 'months' / '2024-01' / 'catalogue.json'
    catalogue.write_text('{}')
    with pytest.raises(ValueError):
        export_manifest([path])
