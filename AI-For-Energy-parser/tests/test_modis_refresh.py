import pytest
from src.orchestration.modis_refresh import validate_request,periods_for_year

def test_scope_residual_identity_and_native_tile_set():
    from src.orchestration.modis_refresh import scope_definition
    scope=scope_definition('data/assessment_context/balkhash-alakol-kz-scope.json')
    assert scope['zone_count']==218
    assert scope['aggregate_id']=='balkhash-alakol-kz-v1-basin'


def test_completed_year_and_snow_calendar():
    assert validate_request('et',2000)==('et',2000)
    assert len(periods_for_year(2024))==46
    assert periods_for_year(2024)[-1]=='2024-12-26'
    assert periods_for_year(2023)[-1]=='2023-12-27'


@pytest.mark.parametrize('dataset,year',[('other',2024),('et',1999),('snow',2099),('et',True)])
def test_invalid_request(dataset,year):
    with pytest.raises(ValueError):validate_request(dataset,year)


def test_annual_partial_period_units_and_nulls():
    from scripts.ingest_water_energy_context import et_metrics
    row={'mean_et_kg_m2_year':None,'mean_pet_kg_m2_year':None,'valid_fraction':0,'mean_interpolated_input_days_percent':None}
    result=et_metrics(row,'2000-02-18','2000-12-31')
    assert result['modis_et_mm_source_period']==(None,'mm/source_period')
    assert result['modis_valid_fraction']==(0,'fraction')


def test_catalog_year_parameters(monkeypatch):
    from shapely.geometry import box
    from scripts import build_basin_modis_et as et,build_basin_modis_snow as snow
    requests=[]
    def fake(method,url,**kwargs):requests.append(kwargs['json']['datetime']);return {'features':[],'links':[]}
    monkeypatch.setattr(et,'public_json',fake)
    assert et.catalog(box(0,0,1,1),[2023])==([],1)
    assert requests==['2023-01-01T00:00:00Z/2023-12-31T23:59:59Z']
    requests.clear();assert snow.catalog(box(0,0,1,1),2023)==([],12)
    assert all(x.startswith('2023-')for x in requests)
    assert '2023-02-28' in requests[1]


def test_period_source_conflict_rejected():
    from src.orchestration.modis_refresh import reject_period_duplicates
    row={'reference_feature_id':'HydroBASINS:1','metric':'modis_et_mm_year','metadata':{'period_start':'2024-01-01'},'asset_id':'original'}
    reject_period_duplicates([row],[row])
    with pytest.raises(ValueError):reject_period_duplicates([dict(row,asset_id='changed')],[row])
