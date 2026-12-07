import pytest
from src.orchestration import jrc_refresh as refresh


@pytest.mark.parametrize('months',[[],['2024-01','2024-01'],['2025-01'],['2024-13']])
def test_invalid_months_fail(months):
    with pytest.raises(ValueError):refresh.validate_months(months)


def test_months_sorted_and_product_version_bounded():
    assert refresh.validate_months(['2024-03','2022-01'])==['2022-01','2024-03']


def test_accounting_preserves_null_and_rejects_foreign_zones():
    p={'scope_id':refresh.SCOPE,'month':'2024-01','boundary_sha256':'b','zones_sha256':'z','records':[
        {'zone_id':identifier,'month':'2024-01','grid_area_km2':1.,'observed_area_km2':0.,'no_observation_area_km2':1.,'observed_water_area_km2':None,'observed_dry_area_km2':None,'observed_area_fraction':0.}
        for identifier in ['1','ili-balkhash-full-basin']]}
    refresh.validate_publication(p,'2024-01',{'1'},'b','z')
    p['records'][0]['observed_water_area_km2']=0.
    with pytest.raises(ValueError):refresh.validate_publication(p,'2024-01',{'1'},'b','z')


def test_load_requires_apply():
    with pytest.raises(ValueError):refresh.run(['2024-01'],load_dwh=True)


def test_new_scope_validation_keeps_residual_and_aggregate_distinct():
    p={'scope_id':'balkhash-alakol-kz-v1','month':'2024-01','boundary_sha256':'b','zones_sha256':'z','records':[
        {'zone_id':i,'month':'2024-01','grid_area_km2':1.,'observed_area_km2':0.,'no_observation_area_km2':1.,'observed_water_area_km2':None,'observed_dry_area_km2':None,'observed_area_fraction':0.}
        for i in ['residual','kz-basin']]}
    refresh.validate_publication(p,'2024-01',{'residual'},'b','z',scope_id=p['scope_id'],aggregate_id='kz-basin')
    assert refresh.expected_rows(p)[0]['scope_id']=='balkhash-alakol-kz-v1'
