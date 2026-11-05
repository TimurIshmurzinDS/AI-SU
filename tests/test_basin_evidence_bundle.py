import importlib
import pytest


def test_exact_month_zone_join_preserves_missing_water_and_population_vintage(monkeypatch):
    m=importlib.import_module('backend.analytics.basin_evidence_bundle')
    climate={'schema_version':'ili-balkhash-precipitation/v1','geometry_sha256':'abc',
        'sources':[{'month':'2024-01','url':'https://source','sha256':'digest'}],
        'zones':[{'zone_id':'ili-balkhash-full-basin'}],
        'observations':[{'zone_id':'ili-balkhash-full-basin','month':'2024-01','precipitation_mm':4,'valid_area_fraction':1}]}
    monkeypatch.setattr(m,'publication',lambda name:climate if 'precipitation' in name else {'boundary':{'sha256':'abc'}})
    monkeypatch.setattr(m,'basin_jrc',lambda **kw:{'status':'ok','rows':[{'observed_water_area_km2':None,'quality_state':'NO_OBSERVATIONS','provenance':{'boundary_sha256':'abc'}}]})
    monkeypatch.setattr(m,'basin_population',lambda *args:{'status':'ok','year':2020,'exposure_inferred':False})
    result=m.basin_evidence_bundle('ili-balkhash-full-basin','2024-01')
    assert result['water']['rows'][0]['observed_water_area_km2'] is None
    assert result['precipitation']['record']['precipitation_mm']==4
    assert result['population_baseline']['year']==2020
    assert result['causal_inference_allowed'] is False
    climate['observations'][0].update(precipitation_mm=None,valid_area_fraction=0)
    missing=m.basin_evidence_bundle('ili-balkhash-full-basin','2024-01')
    assert {'layer':'precipitation','status':'NO_OBSERVATIONS'} in missing['gaps']
    climate['geometry_sha256']='wrong'
    assert m.basin_evidence_bundle('ili-balkhash-full-basin','2024-01')['precipitation']['status']=='geometry_mismatch'


def test_unavailable_historical_period_is_explicit_not_zero():
    m=importlib.import_module('backend.analytics.basin_evidence_bundle')
    with pytest.raises(ValueError):m.basin_evidence_bundle('../x','2024-01')
    with pytest.raises(ValueError):m.basin_evidence_bundle('ili-balkhash-full-basin','2024-13')
