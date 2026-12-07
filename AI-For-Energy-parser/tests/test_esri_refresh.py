import pytest
from datetime import date
from src.orchestration import esri_refresh as r


@pytest.mark.parametrize('year',[2016,2026,True,'2024'])
def test_invalid_years(year):
    with pytest.raises(ValueError):r.validate_year(year,today=date(2026,11,18))


def test_complete_year_is_supported_without_claiming_provider_availability():
    assert r.validate_year(2025,today=date(2026,11,18))==2025


def test_missing_values_remain_null():
    result=r.esri_metrics({'valid_pixels':0,'class_grid_area_km2':{},'valid_fraction':0.})
    assert all(value[0] is None for key,value in result.items() if key!='esri_valid_fraction')


def test_load_requires_apply():
    with pytest.raises(ValueError):r.run(2023,load_dwh=True)


def test_real_cached_publication_preserves_all_193_zone_classes_and_units():
    payload=r.payload_for(r.kernel.BASE/'esri-2023/manifest.json',2023)
    assert len(payload['assets'])==1 and len(payload['records'])==1930
    assert len({x['reference_feature_id'] for x in payload['records']})==193
    assert {x['unit'] for x in payload['records']}=={'fraction','km2_sampled_300m'}
    assert all(x['metadata']['classification_cloud_class_retained'] for x in payload['records'])
