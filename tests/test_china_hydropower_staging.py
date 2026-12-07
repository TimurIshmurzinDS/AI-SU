from shapely.geometry import box
from scripts.stage_china_hydropower import select_rows, identity_candidate

def test_exact_scope_and_country_exclude_adjacent_and_invalid_coordinates():
    rows=[{'Country/Area 1':'China','Latitude':44,'Longitude':82,'GEM unit ID':'inside'},
          {'Country/Area 1':'China','Latitude':47,'Longitude':86,'GEM unit ID':'outside'},
          {'Country/Area 1':'Kazakhstan','Latitude':44,'Longitude':82,'GEM unit ID':'other'},
          {'Country/Area 1':'China','Latitude':None,'Longitude':82,'GEM unit ID':'missing'}]
    accepted,rejected=select_rows(rows,box(80,42,85,46))
    assert [x['GEM unit ID'] for x in accepted]==['inside']
    assert len(rejected)==2

def test_identity_requires_provider_id_or_explicit_review_never_fuzzy_name():
    row={'GEM location ID':'L1','Project Name':'Wenquan','Location Accuracy':'approximate'}
    result=identity_candidate(row,{}, {})
    assert result['canonical_entity_id'] is None
    assert result['coordinate_status']=='SOURCE_APPROXIMATE_NOT_VALIDATED'
    assert identity_candidate(row,{'L1':'ent_existing'}, {})['canonical_entity_id']=='ent_existing'

def test_conflicting_provider_and_review_mapping_is_refused():
    import pytest
    with pytest.raises(ValueError):identity_candidate({'GEM location ID':'L1','Location Accuracy':'exact'},{'L1':'a'},{'L1':'b'})
