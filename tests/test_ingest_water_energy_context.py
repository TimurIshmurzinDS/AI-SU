import pytest
from scripts.ingest_water_energy_context import esri_metrics, checked_rows, snow_summary, et_metrics, water_index_metrics, checked_snow_periods
from datetime import date,timedelta


def test_missing_landcover_does_not_become_zero_water():
    rows=esri_metrics({'valid_pixels':0,'valid_fraction':0,'class_grid_area_km2':{}})
    assert rows['esri_class_1_area_km2_sampled'][0] is None
    assert esri_metrics({'valid_pixels':10,'valid_fraction':1,'class_grid_area_km2':{}})['esri_class_1_area_km2_sampled'][0]==0


def test_zone_period_rows_reject_duplicate_and_missing():
    with pytest.raises(ValueError): checked_rows([{'zone_id':'1'},{'zone_id':'1'}],{'1','2'})
    with pytest.raises(ValueError): checked_rows([{'zone_id':'1'}],{'1','2'})


def test_snow_summary_keeps_missing_and_declares_composite_count():
    result=snow_summary([{'zone_id':'1','grid_pixels':10,'observed_land_pixels':0,'snow_fraction_of_observed_land':None},
                         {'zone_id':'1','grid_pixels':10,'observed_land_pixels':5,'snow_fraction_of_observed_land':0.8}])
    assert result['1']['snow_fraction_mean']==0.8
    assert result['1']['observed_fraction_mean']==0.25
    assert result['1']['nonmissing_snow_periods']==1


def test_partial_year_et_is_not_annualized():
    row={'mean_et_kg_m2_year':200,'mean_pet_kg_m2_year':400,'valid_fraction':.8,'mean_interpolated_input_days_percent':25}
    partial=et_metrics(row,'2000-02-18','2000-12-31')
    assert partial['modis_et_mm_source_period']==(200,'mm/source_period')
    assert 'modis_et_mm_year' not in partial
    assert et_metrics(row,'2024-01-01','2024-12-31')['modis_et_mm_year']==(200,'mm/year')


def test_water_index_missing_is_not_zero_and_duplicate_snow_periods_fail():
    assert water_index_metrics({'valid_pixels':0,'mndwi_mean':None,'valid_fraction':0})['mndwi_mean'][0] is None
    with pytest.raises(ValueError):water_index_metrics({'valid_pixels':0,'mndwi_mean':0,'valid_fraction':0})
    periods=[{'period_start':(date(2024,1,1)+timedelta(days=i*8)).isoformat()} for i in range(46)]
    assert checked_snow_periods(periods)==periods
    periods[-1]=periods[0]
    with pytest.raises(ValueError):checked_snow_periods(periods)
