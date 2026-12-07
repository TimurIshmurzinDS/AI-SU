from copy import deepcopy
import pytest
from scripts import build_balkhash_alakol_jrc as module

def fixture(monkeypatch):
    monkeypatch.setattr(module.kernel,'sha',lambda p:'zones')
    scope={'scope_id':'balkhash-alakol-kz-v1','zone_ids':['4070000000','residual'],
        'aggregate_id':'balkhash-alakol-kz-full-basin','boundary_sha256':'boundary','zones_path':'zones'}
    rows=[dict(zone_id=z,month='2024-01',grid_area_km2=1.,observed_area_km2=0.,no_observation_area_km2=1.,
        observed_water_area_km2=None,observed_dry_area_km2=None,observed_area_fraction=0.) for z in scope['zone_ids']+[scope['aggregate_id']]]
    return scope,dict(scope_id=scope['scope_id'],boundary_sha256='boundary',zones_sha256='zones',month='2024-01',records=rows,sources=[])

def test_missing_native_source_proof_is_rejected(monkeypatch):
    scope,data=fixture(monkeypatch)
    with pytest.raises(ValueError,match='source'):module.validate_month(data,scope)

@pytest.mark.parametrize('bad',['zone','scope','boundary','period','missingness'])
def test_zone_scope_period_and_missingness_are_not_relabelled(monkeypatch,bad):
    scope,data=fixture(monkeypatch)
    if bad=='zone':data['records'].pop()
    elif bad=='scope':data['scope_id']='ili-balkhash-connected-v1'
    elif bad=='boundary':data['boundary_sha256']='old'
    elif bad=='period':data['records'][0]['month']='2023-01'
    else:data['records'][0]['observed_water_area_km2']=0.
    with pytest.raises(ValueError):module.validate_month(data,scope)
