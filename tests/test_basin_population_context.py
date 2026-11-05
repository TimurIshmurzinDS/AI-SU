import importlib
import pytest


def test_population_is_historical_context_and_missing_value_remains_null(monkeypatch):
    module=importlib.import_module('backend.analytics.basin_population')
    data={'schema_version':'ili-balkhash-population/v1','boundary_sha256':'verified','years':[2010,2020],
        'zone_count':1,'records':[{'zone_id':'ili-balkhash-full-basin','year':y,'estimated_population':None,
            'observed_area_fraction':0} for y in [2010,2020]],'sources':[],'limitations':['Historical model']}
    monkeypatch.setattr(module,'publication',lambda name: data if 'population' in name else {'boundary':{'sha256':'verified'}})
    result=module.basin_population()
    assert result['record']['estimated_population'] is None
    assert result['exposure_inferred'] is False
    data['boundary_sha256']='other'
    assert module.basin_population()['status']=='geometry_mismatch'


def test_invalid_population_selector_rejected():
    from backend.analytics.basin_population import basin_population
    with pytest.raises(ValueError):basin_population(year=2026)
    with pytest.raises(ValueError):basin_population(zone_id='../file')


def test_population_rejects_incomplete_zone_year_matrix(monkeypatch):
    module=importlib.import_module('backend.analytics.basin_population')
    data={'schema_version':'ili-balkhash-population/v1','boundary_sha256':'verified','years':[2010,2020],
        'zone_count':2,'records':[{'zone_id':z,'year':y,'estimated_population':1,'observed_area_fraction':1}
            for z,y in [('ili-balkhash-full-basin',2010),('ili-balkhash-full-basin',2020),('4070000001',2010),('4070000002',2020)]]}
    monkeypatch.setattr(module,'publication',lambda name:data if 'population' in name else {'boundary':{'sha256':'verified'}})
    assert module.basin_population()['status']=='incomplete_publication'


def test_population_rejects_counts_without_observed_cells(monkeypatch):
    module=importlib.import_module('backend.analytics.basin_population')
    data={'schema_version':'ili-balkhash-population/v1','boundary_sha256':'verified','years':[2020],
        'zone_count':1,'records':[{'zone_id':'ili-balkhash-full-basin','year':2020,
            'estimated_population':12,'observed_area_fraction':0}]}
    monkeypatch.setattr(module,'publication',lambda name:data if 'population' in name else {'boundary':{'sha256':'verified'}})
    assert module.basin_population()['status']=='invalid_values'
