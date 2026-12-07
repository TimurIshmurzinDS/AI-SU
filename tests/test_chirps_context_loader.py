import copy
import pytest
from scripts.ingest_chirps_basin_context import build_records, check_duplicates, immutable_json


def sample():
    return {'aggregation':'exact cell intersection', 'observations':[
        {'zone_id':'1','month':'2024-02','precipitation_mm':None,'valid_area_fraction':0,
         'source_window_sha256':'abc','valid_pixels':0},
        {'zone_id':'ili-balkhash-full-basin','month':'2024-02','precipitation_mm':0,
         'valid_area_fraction':1,'source_window_sha256':'abc'}]}


def test_null_calendar_and_basin_separation():
    rows,basin=build_records(sample(),{'2024-02':{'asset_id':'asset_a','sha256':'abc'}},{'1'})
    assert len(rows)==2 and len(basin)==1
    assert rows[0]['value_numeric'] is None
    assert rows[1]['value_numeric']==0
    assert rows[0]['metadata']['period_end']=='2024-02-29'
    assert rows[0]['metadata']['display_on_map'] is False
    assert rows[0]['unit']=='mm'


@pytest.mark.parametrize('change',['duplicate','unknown','hash','negative','fraction'])
def test_invalid_publication_rejected(change):
    p=sample()
    if change=='duplicate':p['observations'].append(copy.deepcopy(p['observations'][0]))
    if change=='unknown':p['observations'][0]['zone_id']='2'
    if change=='hash':p['observations'][0]['source_window_sha256']='wrong'
    if change=='negative':p['observations'][0]['precipitation_mm']=-1
    if change=='fraction':p['observations'][0]['valid_area_fraction']=2
    with pytest.raises(ValueError):build_records(p,{'2024-02':{'asset_id':'asset_a','sha256':'abc'}},{'1'})


def test_semantic_duplicate_different_source_fails():
    rows,_=build_records(sample(),{'2024-02':{'asset_id':'asset_a','sha256':'abc'}},{'1'})
    class Connection:
        def execute(self,*args):return self
        def mappings(self):return [{**rows[0],'asset_id':'asset_other'}]
    with pytest.raises(ValueError,match='Conflicting CHIRPS'):
        check_duplicates({'scope_id':'scope','records':rows},Connection())


def test_immutable_normalization_preserves_original(tmp_path):
    p=tmp_path/'proof.json'
    immutable_json(p,{'v':None});before=p.read_bytes()
    immutable_json(p,{'v':None})
    with pytest.raises(ValueError,match='Immutable'):immutable_json(p,{'v':0})
    assert p.read_bytes()==before

def test_explicit_scope_residual_is_not_fabricated_hydrobasins():
    p=sample();p['observations'][0]['zone_id']='scope:residual';p['observations'][1]['zone_id']='scope-basin'
    rows,basin=build_records(p,{'2024-02':{'asset_id':'asset_a','sha256':'abc'}},{'scope:residual'},
        aggregate_id='scope-basin',reference_ids={'scope:residual':'ManagementResidual:scope:residual'})
    assert len(rows)==2 and len(basin)==1
    assert rows[0]['reference_feature_id']=='ManagementResidual:scope:residual'
