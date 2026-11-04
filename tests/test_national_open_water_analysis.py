"""Actual small archive products, not real national observations."""
from copy import deepcopy

import pytest

from tests.test_national_open_water_campaign import tiny_registry, plan, pixels, SyntheticArchive
from tests.test_national_open_water_registry import build


def processed(tmp_path):
    from backend.eo.national_campaign import save_campaign,run_campaign
    registry = tiny_registry()
    path = save_campaign(plan(registry),tmp_path)
    assert run_campaign(path,max_tiles=2,archive=SyntheticArchive(),reader=pixels)['state'] == 'COMPLETE'
    return registry,path/'jobs'


def test_two_registered_rivers_with_same_scope_do_not_borrow_series_or_masks(tmp_path):
    from backend.eo.archive_analysis import analyze_archive_surface_area
    registry,root = processed(tmp_path)
    first = analyze_archive_surface_area('ent_river_0','2024-05-01','2024-05-31',root=root,registry=registry)
    second = analyze_archive_surface_area('ent_river_1','2024-05-01','2024-05-31',root=root,registry=registry)
    assert first['label'] == 'Fixture 0' and second['label'] == 'Fixture 1'
    assert len(first['series']) == len(second['series']) == 1
    assert first['series'][0]['monthly'][0]['area_km2'] > 0
    assert second['series'][0]['monthly'][0]['area_km2'] == 0
    assert first['series'][0]['job_id'] != second['series'][0]['job_id']
    assert first['series'][0]['aoi_spatial_id'] == 'ent_river_0-corridor-v1'
    assert second['series'][0]['aoi_spatial_id'] == 'ent_river_1-corridor-v1'
    assert first['processing_jobs_started'] == second['processing_jobs_started'] == 0
    assert all('sha256=' in tile['url'] for item in (first,second)
               for tile in item['series'][0]['observations'][0]['mask_tiles'])


def test_registered_component_or_geometry_revision_mismatch_returns_no_borrowed_data(tmp_path):
    from backend.eo.archive_analysis import analyze_archive_surface_area
    registry,root = processed(tmp_path)
    records = deepcopy(registry['records'])
    records[0]['components'][0]['component_id'] = 'new-revision-no-data'
    altered = build(records)
    result = analyze_archive_surface_area('ent_river_0','2024-05-01','2024-05-31',root=root,registry=altered)
    assert result['state'] == 'NO_DATA' and result['series'] == [] and result['jobs'] == []


def test_unregistered_id_has_explicit_contract_and_no_foreign_rows(tmp_path):
    from backend.eo.archive_analysis import analyze_archive_surface_area
    result = analyze_archive_surface_area('ent_unknown','2024-05-01','2024-05-31',root=tmp_path,registry=tiny_registry())
    assert result['state'] == 'NO_DATA'
    assert 'NATIONAL_ENTITY_NOT_REGISTERED' in result['warnings']
    assert result['series'] == [] and result['processing_jobs_started'] == 0


def test_insufficient_resolution_suppresses_existing_numeric_area_instead_of_showing_false_precision(tmp_path):
    from backend.eo.archive_analysis import analyze_archive_surface_area
    registry,root = processed(tmp_path)
    records = deepcopy(registry['records'])
    records[0]['resolution_suitability'] = {'status':'INSUFFICIENT_SPATIAL_RESOLUTION',
                                          'assessment_note':'Synthetic independent review rejected pixel support'}
    result = analyze_archive_surface_area('ent_river_0','2024-05-01','2024-05-31',root=root,registry=build(records))
    assert result['state'] == 'NO_DATA'
    assert result['series'] == []
    assert 'INSUFFICIENT_SPATIAL_RESOLUTION' in result['warnings']


def test_geometry_lookup_is_exact_entity_component_sha_and_never_pilot_bbox(tmp_path):
    from backend.eo.national_registry import registered_geometry
    registry = tiny_registry()
    component = registry['records'][0]['components'][0]
    result = registered_geometry(registry,'ent_river_0',component['component_id'],component['geometry_sha256'])
    assert result['geometry']['type'] == 'Polygon'
    assert result['object_scope'] == 'KAZAKHSTAN_RIVER'
    assert result['canonical_entity_id'] == 'ent_river_0'
    with pytest.raises(LookupError): registered_geometry(registry,'ent_river_1',component['component_id'],component['geometry_sha256'])
    with pytest.raises(LookupError): registered_geometry(registry,'ent_river_0',component['component_id'],'f'*64)


def test_deployment_registry_is_read_from_operator_configuration_only(tmp_path, monkeypatch):
    from backend.eo.national_registry import load_configured_registry
    registry = tiny_registry()
    path = tmp_path/'registry.json'
    path.write_text(__import__('json').dumps(registry),encoding='utf-8')
    monkeypatch.setenv('AI_SU_NATIONAL_EO_REGISTRY',str(path))
    assert load_configured_registry()['payload_sha256'] == registry['payload_sha256']
    monkeypatch.setenv('AI_SU_NATIONAL_EO_REGISTRY',str(tmp_path/'absent.json'))
    with pytest.raises(ValueError,match='CONFIGURED_REGISTRY_UNAVAILABLE'):
        load_configured_registry()


def test_configured_national_analysis_does_not_fall_back_to_product_catalog(tmp_path, monkeypatch):
    from backend.eo import national_registry, surface_area
    registry = tiny_registry()
    path = tmp_path/'registry.json'
    path.write_text(__import__('json').dumps(registry),encoding='utf-8')
    monkeypatch.setenv('AI_SU_NATIONAL_EO_REGISTRY',str(path))
    monkeypatch.setattr(surface_area,'satellite_product_catalog',
                        lambda **kwargs: (_ for _ in ()).throw(AssertionError('national requests cannot use legacy catalog')),
                        raising=False)
    result = surface_area.analyze_surface_area('ent_river_0','2024-05-01','2024-05-31',products=None)
    assert result['state'] == 'NO_DATA'
    assert result['processing_jobs_started'] == 0
    assert result['series'] == []


def test_configured_registry_unknown_entity_is_explicit_and_does_not_borrow_products(tmp_path, monkeypatch):
    from backend.eo import surface_area
    registry = tiny_registry()
    path = tmp_path/'registry.json'
    path.write_text(__import__('json').dumps(registry),encoding='utf-8')
    monkeypatch.setenv('AI_SU_NATIONAL_EO_REGISTRY',str(path))
    monkeypatch.setattr(surface_area,'satellite_product_catalog',
                        lambda **kwargs: (_ for _ in ()).throw(AssertionError('unregistered entity must not query products')),
                        raising=False)
    result = surface_area.analyze_surface_area('ent_unlisted','2024-05-01','2024-05-31',products=None)
    assert result['state'] == 'NO_DATA'
    assert 'NATIONAL_ENTITY_NOT_REGISTERED' in result['warnings']


def test_surface_geometry_api_uses_exact_national_component_and_sha(tmp_path, monkeypatch):
    from backend.eo import national_registry, routes
    from backend.gis import spatial_representations
    registry = tiny_registry()
    component = registry['records'][0]['components'][0]
    monkeypatch.setattr(national_registry,'load_configured_registry',lambda:registry)
    monkeypatch.setattr(spatial_representations,'preferred_analysis_zone',
                        lambda *args: (_ for _ in ()).throw(AssertionError('must not use approximate fallback')))
    found = routes.surface_area_geometry('ent_river_0',component['component_id'],component['geometry_sha256'])
    assert found['canonical_entity_id'] == 'ent_river_0'
    assert found['geometry'] == component['geometry']
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as error:
        routes.surface_area_geometry('ent_river_1',component['component_id'],component['geometry_sha256'])
    assert error.value.status_code == 404
