from copy import deepcopy
import pytest
from scripts.complete_basin_precipitation_history import merge_publications

def publication(month, value=10):
    return {'schema_version':'v1','geometry_sha256':'boundary','zones_sha256':'zones',
            'zones':[{'zone_id':'basin'},{'zone_id':'zone'}],
            'sources':[{'month':month,'window_sha256':month}],
            'observations':[{'zone_id':z,'month':month,'precipitation_mm':value} for z in ('basin','zone')]}

def test_merge_preserves_existing_rows_without_mutating_inputs():
    old=publication('2025-01');new=publication('2023-01');before=deepcopy(old)
    result=merge_publications(old,new)
    assert old==before
    assert [r for r in result['observations'] if r['month']=='2025-01']==old['observations']
    assert len(result['observations'])==4
    assert merge_publications(result,new)==result

def test_conflicting_overlap_refused():
    with pytest.raises(ValueError,match='conflicting observation'):
        merge_publications(publication('2023-01'),publication('2023-01',20))

def test_source_conflict_refused_even_when_values_match():
    new=publication('2023-01');new['sources'][0]['window_sha256']='changed'
    with pytest.raises(ValueError,match='conflicting source'):
        merge_publications(publication('2023-01'),new)

def test_mismatched_geometry_refused():
    new=publication('2023-01');new['geometry_sha256']='elsewhere'
    with pytest.raises(ValueError,match='geometry_sha256'):
        merge_publications(publication('2025-01'),new)

def test_duplicate_or_incomplete_zone_month_refused():
    old=publication('2025-01');new=publication('2023-01')
    new['observations'].append(new['observations'][0])
    with pytest.raises(ValueError,match='duplicate'):merge_publications(old,new)
    new['observations']=new['observations'][:1]
    with pytest.raises(ValueError,match='zone-month'):merge_publications(old,new)
