"""Synthetic registry declarations, not real country/river evidence."""
from copy import deepcopy
import hashlib
import importlib.util
import json

import pytest
from shapely.geometry import mapping, shape


def module():
    assert importlib.util.find_spec('backend.eo.national_registry') is not None, 'National registry is not implemented'
    from backend.eo import national_registry
    return national_registry


def digest(geometry):
    canonical = mapping(shape(geometry).normalize())
    return hashlib.sha256(json.dumps(canonical, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def polygon(west=50, south=45, east=51, north=46):
    return {'type': 'Polygon', 'coordinates': [[[west,south],[east,south],[east,north],[west,north],[west,south]]]}


def source(kind='POLYGON'):
    return {'source_name': 'Synthetic fixture only', 'source_url': 'https://example.invalid/source',
            'source_sha256': 'a'*64, 'retrieved_at': '2026-10-27T05:00:00Z', 'evidence_geometry_kind': kind}


def boundary():
    geometry = polygon(46,39,88,56)
    return {'country_code':'KZ', 'geometry': geometry, 'geometry_sha256':digest(geometry), 'source':source('COUNTRY_BOUNDARY')}


def record(entity='ent_test_ural', label='Урал', alias='Жайық'):
    geometry = polygon()
    return {'entity_id':entity, 'entity_type':'RIVER', 'label':label, 'aliases':[alias],
            'canonical_binding':{'entity_id':entity, 'status':'REVIEWED_SOURCE_BINDING', 'source':source('IDENTITY_BINDING')},
            'resolution_suitability':{'status':'UNASSESSED'},
            'components':[{'component_id':entity+'-corridor-v1', 'geometry':geometry,
                'geometry_sha256':digest(geometry), 'geometry_role':'SEARCH_ENVELOPE',
                'source':source('LINE_DERIVED_CORRIDOR'), 'complete_reference_geometry':False,
                'method':'Explicit synthetic search corridor', 'limitations':['Not a shoreline'],
                'country_clip':{'country_code':'KZ','boundary_sha256':boundary()['geometry_sha256']}}]}


def build(records=None, country=None):
    return module().build_national_registry(records or [record()], country_boundary=country or boundary(), version='test-v2')


def test_western_kazakhstan_geometry_is_supported_without_changing_v1_pilot():
    registry = build()
    assert registry['schema'] == 'ai-su-national-open-water-registry/v2'
    item = registry['records'][0]
    assert item['entity_id'] == 'ent_test_ural'
    assert shape(item['components'][0]['geometry']).bounds == (50,45,51,46)
    assert item['resolution_suitability']['status'] == 'UNASSESSED'
    from backend.eo.aoi_registry import OBJECT_SCOPES
    assert OBJECT_SCOPES == {'BALKHASH_LAKE','ILI_KAZAKHSTAN_RIVER','ILI_DELTA'}


@pytest.mark.parametrize('fault', ['foreign_geometry','bad_country_sha','bad_component_sha','point','duplicate_component',
                                  'missing_binding','wrong_binding','incomplete_promoted','unknown_resolution','unsafe_id'])
def test_invalid_or_unproven_registry_declarations_fail_closed(fault):
    row, country = record(), boundary()
    component = row['components'][0]
    if fault == 'foreign_geometry':
        component['geometry'] = polygon(100,45,101,46); component['geometry_sha256'] = digest(component['geometry'])
    elif fault == 'bad_country_sha': country['geometry_sha256'] = 'b'*64
    elif fault == 'bad_component_sha': component['geometry_sha256'] = 'b'*64
    elif fault == 'point': component['geometry'] = {'type':'Point','coordinates':[50,45]}
    elif fault == 'duplicate_component': row['components'].append(deepcopy(component))
    elif fault == 'missing_binding': row.pop('canonical_binding')
    elif fault == 'wrong_binding': row['canonical_binding']['entity_id'] = 'ent_some_other_river'
    elif fault == 'incomplete_promoted': component['complete_reference_geometry'] = True
    elif fault == 'unknown_resolution': row['resolution_suitability']['status'] = 'PERFECT'
    elif fault == 'unsafe_id': row['entity_id'] = '../outside'
    with pytest.raises(ValueError): build([row], country)


def test_same_name_requires_selection_not_first_match_and_does_not_merge_fragments():
    registry = build([record(), record('ent_another_ural')])
    api = module()
    assert api.resolve_registry_entity(registry, 'Жайық')['state'] == 'AMBIGUOUS'
    assert api.resolve_registry_entity(registry, 'ent_test_ural')['record']['entity_id'] == 'ent_test_ural'
    assert api.resolve_registry_entity(registry, 'Nonexistent river')['state'] == 'NOT_REGISTERED'
    assert len(registry['records']) == 2


def test_load_verifies_full_registry_payload_not_only_record_count(tmp_path):
    path = tmp_path/'registry.json'
    registry = build()
    path.write_text(json.dumps(registry), encoding='utf-8')
    assert module().load_national_registry(path)['records'][0]['label'] == 'Урал'
    registry['records'][0]['label'] = 'Unreviewed replacement'
    path.write_text(json.dumps(registry), encoding='utf-8')
    with pytest.raises(ValueError, match='CHECKSUM'): module().load_national_registry(path)
