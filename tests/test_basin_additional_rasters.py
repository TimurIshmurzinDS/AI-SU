from shapely.geometry import box, mapping
from scripts.build_basin_additional_rasters import select_items


def test_esri_filters_year_and_false_dateline_footprint():
    def item(identifier, bounds):
        return {'id':identifier,'geometry':mapping(box(*bounds))}
    selected = select_items([item('43T-2023',(72,40,78,48)),item('43T-2022',(72,40,78,48)),
                             item('60U-2023',(-180,48,180,56)),item('45T-2023',(84,40,90,48))],box(73,43,80,49),'esri',2023)
    assert [x['id'] for x in selected] == ['43T-2023']


def test_nasadem_exact_geometry_selection():
    items=[{'id':'inside','geometry':mapping(box(75,43,76,44))},
           {'id':'outside','geometry':mapping(box(90,43,91,44))}]
    assert [x['id'] for x in select_items(items,box(73,42,80,49),'nasadem',None)] == ['inside']


def test_public_signer_reuses_container_token(monkeypatch):
    import scripts.build_basin_additional_rasters as module
    module.TOKENS.clear(); calls=[]
    class Response:
        status_code=200
        def json(self): return {'msft:expiry':'2099-01-01T00:00:00Z','token':'example-public-token'}
    def get(url, **kwargs):
        calls.append(url); return Response()
    monkeypatch.setattr(module.requests,'get',get)
    first=module.signed_url('https://example.blob.core.windows.net/data/a.tif')
    second=module.signed_url('https://example.blob.core.windows.net/data/b.tif')
    assert first.endswith('a.tif?example-public-token') and second.endswith('b.tif?example-public-token')
    assert len(calls)==1
    module.TOKENS.clear()
def test_missing_offline_catalog_never_downloads(tmp_path):
    import pytest
    from shapely.geometry import box
    from scripts.build_basin_additional_rasters import catalog
    with pytest.raises(ValueError,match='allow_download'):
        catalog('esri',2024,box(70,40,80,50),tmp_path,allow_download=False)


def test_missing_offline_tile_never_requests_token(monkeypatch):
    import pytest
    import scripts.build_basin_additional_rasters as kernel
    monkeypatch.setattr(kernel,'signed_url',lambda url:pytest.fail('Unexpected transfer'))
    with pytest.raises(ValueError,match='allow_download'):
        kernel.download({'id':'missing-unit-test-tile','assets':{'data':{'href':'https://example.org/source.tif'}}},'esri',allow_download=False)

