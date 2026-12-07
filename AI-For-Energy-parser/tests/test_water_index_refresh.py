import pytest
from src.orchestration import water_index_refresh as w


def test_period_and_dataset_guards():
    assert w.checked_request('hls','2024-06-01','2024-09-30',128)['dataset']=='hls'
    for args in [('other','2024-06-01','2024-09-30',128),('hls','2023-01-01','2024-12-31',128),('hls','2024-01-01','2024-01-31',0)]:
        with pytest.raises(ValueError):w.checked_request(*args)


def test_asset_identity_distinguishes_period_and_provider_even_same_pixels():
    a=w.asset_identity('hls','2024-01-01','2024-01-31','sha')
    assert a!=w.asset_identity('hls','2024-02-01','2024-02-29','sha')
    assert a!=w.asset_identity('landsat','2024-01-01','2024-01-31','sha')
    assert a==w.asset_identity('hls','2024-01-01','2024-01-31','sha')


def test_duplicate_provider_period_rejected_but_other_provider_allowed():
    row={'asset_id':'a','metadata':{'dataset_label':'HLS Sentinel-2 MNDWI','period_start':'2024-01-01','period_end':'2024-01-31'}}
    w.reject_period_duplicates([row],[row])
    with pytest.raises(ValueError):w.reject_period_duplicates([row],[{**row,'asset_id':'other'}])
    w.reject_period_duplicates([row],[{'asset_id':'other','metadata':{**row['metadata'],'dataset_label':'Landsat 8/9 MNDWI'}}])


def test_only_revision_of_same_baseline_can_coexist():
    row={'asset_id':'a','metadata':{'dataset_label':'HLS Sentinel-2 MNDWI','period_start':'2024-01-01','period_end':'2024-01-31'}}
    revision={'asset_id':'b','metadata':{**row['metadata'],'supersedes_asset_id':'a'}}
    w.reject_period_duplicates([row],[revision])
    with pytest.raises(ValueError):w.reject_period_duplicates([row],[{**revision,'metadata':{**revision['metadata'],'supersedes_asset_id':'unrelated'}}])


def test_uncached_catalog_and_band_never_network_without_authorization(tmp_path,monkeypatch):
    from shapely.geometry import box
    monkeypatch.setattr(w.kernel.requests,'request',lambda *args,**kwargs:pytest.fail('network called'))
    with pytest.raises(ValueError,match='authorization'):
        w.kernel.catalog('hls',box(70,40,80,50),tmp_path,start='2024-01-01',end='2024-01-31',allow_download=False)
    monkeypatch.setattr(w.kernel,'STORE',tmp_path)
    with pytest.raises(ValueError,match='authorization'):
        w.kernel.download_asset({'id':'new','assets':{'B03':{'href':'https://example.invalid/band'}}},'B03','hls',False)
