"""AOI observability must not masquerade as water-area accuracy."""
import importlib.util

import pytest


def support(**updates):
    assert importlib.util.find_spec('backend.eo.measurement_support') is not None, 'Measurement support diagnostic missing'
    from backend.eo.measurement_support import measurement_support
    row = {'aoi_area_km2':100,'unknown_area_km2':4,'water_area_km2':2,'valid_pixel_fraction':.96}
    return measurement_support(row|updates)


def test_high_aoi_coverage_can_coexist_with_large_water_area_uncertainty():
    result = support()
    assert result['state'] == 'CONSISTENT_UNVALIDATED'
    assert result['valid_aoi_fraction'] == .96
    assert result['known_water_area_km2'] == 2
    assert result['water_area_bounds_km2'] == [2,6]
    assert result['unknown_to_known_water_percent'] == 200
    assert result['classification_accuracy_percent'] is None
    assert result['bounds_are_statistical_confidence_interval'] is False


@pytest.mark.parametrize('updates',[
    {'aoi_area_km2':0},{'unknown_area_km2':101},{'unknown_area_km2':-1},
    {'water_area_km2':97},{'water_area_km2':-1},{'valid_pixel_fraction':.99},
    {'aoi_area_km2':float('nan')},{'unknown_area_km2':float('inf')},
])
def test_inconsistent_mass_balance_or_fraction_is_not_a_verified_measurement(updates):
    result = support(**updates)
    assert result['state'] == 'INCONSISTENT_EVIDENCE'
    assert result['classification_accuracy_percent'] is None


def test_missing_unknown_area_is_not_zero_and_measured_zero_is_not_missing():
    missing = support(unknown_area_km2=None)
    assert missing['state'] == 'INSUFFICIENT_EVIDENCE'
    assert missing['water_area_bounds_km2'] is None
    dry = support(water_area_km2=0,unknown_area_km2=0,valid_pixel_fraction=1)
    assert dry['state'] == 'CONSISTENT_UNVALIDATED'
    assert dry['water_area_bounds_km2'] == [0,0]
    assert dry['unknown_to_known_water_percent'] is None


def test_archive_rows_publish_denominator_and_uncertainty_not_just_96_percent(tmp_path):
    import numpy as np
    from backend.eo.test_archive_analysis import create,Archive
    from backend.eo.archive_analysis import analyze_archive_surface_area,BALKHASH_ENTITY_ID
    from backend.eo import archive_jobs
    folder = create(tmp_path)
    def reader(source,tile):
        dims = tile['height'],tile['width']
        return {'green':np.full(dims,.2),'nir':np.full(dims,.05),
                'scl':np.full(dims,6,dtype='uint8'),'valid':np.ones(dims,bool)}
    archive_jobs.run_job(folder,archive=Archive(),reader=reader)
    result = analyze_archive_surface_area(BALKHASH_ENTITY_ID,'2024-01-01','2024-02-29',root=tmp_path)
    row = result['series'][0]['monthly'][0]
    assert row['measurement_support']['state'] == 'CONSISTENT_UNVALIDATED'
    assert row['measurement_support']['valid_aoi_fraction'] == pytest.approx(1)
    assert row['measurement_support']['classification_accuracy_percent'] is None
    assert row['measurement_support']['aoi_area_km2'] > 0
    assert result['series'][0]['observations'][0]['scene_coverage_fraction'] is None
    from backend.eo.surface_area import surface_area_markdown
    text = surface_area_markdown([result])
    assert 'CV — коэффициент временной вариации, а не точность' in text
    assert 'валидное покрытие AOI не является точностью' in text


def test_report_preserves_observed_zero_without_crashing_on_undefined_cv():
    from backend.eo.test_surface_area import product
    from backend.eo.surface_area import analyze_surface_area,surface_area_markdown
    result = analyze_surface_area('ent_balkhash','2024-01-01','2025-01-31',products=[
        product('dry-a','2024-01-15',0),product('dry-b','2025-01-15',0)])
    assert result['series'][0]['descriptive_diagnostics']['coefficient_of_variation_percent'] is None
    text = surface_area_markdown([result])
    assert 'CV не определён при нулевой средней площади' in text
    assert 'CV 0%' not in text


def test_checksum_valid_but_arithmetically_inconsistent_month_blocks_analysis_publication(tmp_path):
    from backend.eo.test_archive_analysis import create,Archive,reader
    from backend.eo import archive_jobs
    from backend.eo.archive_analysis import analyze_archive_surface_area,BALKHASH_ENTITY_ID
    folder = create(tmp_path)
    archive_jobs.run_job(folder,archive=Archive(),reader=reader)
    month = archive_jobs._load(folder/'months/2024-01/result.json')
    month['summary']['unknown_area_km2'] = -1
    archive_jobs._atomic_json(folder/'months/2024-01/result.json',month)
    result = archive_jobs._load(folder/'result.json')
    result['monthly'][0]['unknown_area_km2'] = -1
    archive_jobs._atomic_json(folder/'result.json',result)
    archive_jobs.publish_job(folder)
    analysis = analyze_archive_surface_area(BALKHASH_ENTITY_ID,'2024-01-01','2024-02-29',root=tmp_path)
    assert analysis['state'] == 'INTEGRITY_FAILED'
    row = analysis['series'][0]['monthly'][0]
    assert row['area_km2'] is None and row['area_lower_km2'] is None and row['area_upper_km2'] is None
    assert row['comparative_eligible'] is False
    assert 'MEASUREMENT_SUPPORT_INCONSISTENT' in analysis['warnings']


@pytest.mark.parametrize(('quality','expected'), [('PARTIAL','PARTIAL'),('INTEGRITY_FAILED','INTEGRITY_FAILED')])
def test_split_ili_attachment_never_upgrades_bad_quality_to_complete(quality,expected):
    from backend.eo.surface_area import _split_ili_attachments
    analysis = {'analysis_id':'test','state':'PARTIAL','series':[{
        'object_scope':'ILI_KAZAKHSTAN_RIVER','summary':{'missing_months':[]},
        'monthly':[{'month':'2024-05','quality_state':quality,'comparative_eligible':False}],
    }],'jobs':[],'warnings':[]}
    river = _split_ili_attachments(analysis)[0]
    assert river['state'] == expected
