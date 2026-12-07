from datetime import date
import pytest
from src.orchestration import gdo_refresh as g


@pytest.mark.parametrize('year',[0,1940,2026,2027,True])
def test_invalid_or_unfinished_year(year):
    with pytest.raises(ValueError):g.validate_year(year,today=date(2026,11,18))


def test_yearly_url_is_derived_from_archived_official_route():
    url=g.year_url(2023)
    assert url.endswith('/spa01_m_gdo_20230101_20231221_t.zip')
    assert url.startswith('https://drought.emergency.copernicus.eu/')


def test_source_period_must_match_request_and_dekad():
    tags={'time':'2023-02-21','35_START_PERIOD':'original','36_END_PERIOD':'original'}
    assert g.checked_period(tags,2023)['period_end']=='2023-02-28'
    with pytest.raises(ValueError):g.checked_period(tags,2024)
    with pytest.raises(ValueError):g.checked_period({**tags,'time':'2023-02-22'},2023)


def test_complete_distinct_year_required():
    starts=[f'2023-{m:02d}-{d:02d}'for m in range(1,13)for d in (1,11,21)]
    g.check_periods(starts,2023)
    for values in [starts[:-1],starts+[starts[0]],starts[:-1]+['2022-12-21']]:
        with pytest.raises(ValueError):g.check_periods(values,2023)


def test_changed_source_for_existing_period_rejected():
    planned=[{'reference_feature_id':'z','metric':'gdo_spi1_valid_fraction','asset_id':'a','metadata':{'period_start':'2023-01-01'}}]
    g.reject_period_duplicates(planned,planned)
    with pytest.raises(ValueError):g.reject_period_duplicates(planned,[{**planned[0],'asset_id':'b'}])


@pytest.mark.parametrize('damage',[None,'grid','proof','period'])
def test_real_native_archive_proofs_and_grid(tmp_path,monkeypatch,damage):
    import numpy as np,rasterio,zipfile
    from rasterio.io import MemoryFile
    from rasterio.transform import from_origin
    archive=tmp_path/'source.zip'
    with zipfile.ZipFile(archive,'w')as z:
        for month in range(1,13):
            for day in (1,11,21):
                resolution=.5 if damage=='grid' and month==2 else .25
                with MemoryFile()as memory:
                    with memory.open(driver='GTiff',width=2,height=2,count=1,dtype='float32',crs='EPSG:4326',transform=from_origin(70,50,resolution,resolution),nodata=float('nan'))as dst:
                        dst.write(np.ones((2,2),dtype='float32'),1)
                        when=f'2023-{month:02d}-{day:02d}' if damage!='period' else '2023-01-01'
                        dst.update_tags(time=when,**{'35_START_PERIOD':when,'36_END_PERIOD':when,'07_DATA_UOM':'dimensionless','28_PRODUCT_VERSION':'2.0.0'})
                    z.writestr(f'{month}-{day}.tif',memory.read())
        z.writestr('copyright.txt','CC BY')
    monkeypatch.setattr(g,'PROJECT',tmp_path)
    proof={'path':'source.zip','sha256':g.digest(archive),'bytes':archive.stat().st_size}
    if damage=='proof':proof['sha256']='wrong'
    if damage:
        with pytest.raises(ValueError):g.audit_archive(proof,2023)
    else:assert len(g.audit_archive(proof,2023)['periods'])==36
