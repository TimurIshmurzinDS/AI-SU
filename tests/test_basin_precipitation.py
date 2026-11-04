import numpy as np
import pytest
from rasterio.transform import from_origin
from shapely.geometry import box, mapping

from scripts.build_basin_precipitation import zonal_month, polygon_weights


def test_area_weighted_mean_and_precipitation_volume_keep_units():
    weights=np.array([[1e6,3e6]])
    result=zonal_month(np.array([[10.,30.]]),weights)
    assert result['precipitation_mm']==25
    assert result['precipitation_volume_m3']==100000
    assert result['valid_area_fraction']==1
    assert result['metric_basis']=='GRIDDED_PRECIPITATION_ESTIMATE_NOT_RUNOFF'


def test_missing_negative_or_nonfinite_cells_are_not_zero_rain():
    result=zonal_month(np.array([[20.,-9999.,np.nan]]),np.array([[1e6,1e6,2e6]]))
    assert result['precipitation_mm']==20
    assert result['valid_area_fraction']==.25
    assert result['precipitation_volume_m3']==20000
    assert result['status']=='PARTIAL_SPATIAL_COVERAGE'
    result=zonal_month(np.array([[-9999.]]),np.array([[1e6]]))
    assert result['precipitation_mm'] is None
    assert result['precipitation_volume_m3'] is None


def test_polygon_fractional_cells_do_not_include_adjacent_basin():
    transform=from_origin(70,46,1,1)
    weights=polygon_weights(mapping(box(70,45,70.5,46)),transform,(1,2))
    assert weights[0,0]>0
    assert weights[0,1]==0
    full=polygon_weights(mapping(box(70,45,71,46)),transform,(1,2))
    assert weights.sum()/full.sum()==pytest.approx(.5,rel=1e-4)
    with pytest.raises(ValueError): zonal_month(np.ones((2,2)),weights)


def test_empty_or_invalid_weights_rejected():
    for weights in (np.zeros((1,1)),np.array([[-1.]]),np.array([[float('inf')]])):
        with pytest.raises(ValueError): zonal_month(np.ones((1,1)),weights)


def test_cached_window_requires_correct_source_identity(tmp_path):
    import hashlib,json
    from scripts.build_basin_precipitation import fetch_window
    bounds=[70.,40.,71.,41.]
    key=hashlib.sha256(json.dumps(bounds).encode()).hexdigest()[:12]
    path=tmp_path/f'chirps-v3-2025-01-{key}.tif'
    path.write_bytes(b'not trusted raster')
    path.with_suffix('.json').write_text(json.dumps({'window_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
        'requested_bounds':bounds,'month':'2024-09','source_url':'https://wrong.example/old.cog','unit':'kelvin'}))
    with pytest.raises(ValueError,match='identity'):
        fetch_window('2025-01',bounds,tmp_path)


def test_full_source_download_is_atomic_and_checksum_checked(tmp_path,monkeypatch):
    import scripts.build_basin_precipitation as module
    class Response:
        headers={'ETag':'source-v1'}
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def raise_for_status(self):pass
        def iter_content(self,chunk_size):yield b'official raster bytes'
    monkeypatch.setattr(module.requests,'get',lambda *args,**kwargs:Response())
    path,meta=module.download_cog('https://example.org/month.cog',tmp_path/'month.cog')
    assert path.read_bytes()==b'official raster bytes'
    assert meta['sha256']==module.digest(path)
    path.write_bytes(b'changed')
    with pytest.raises(ValueError,match='checksum'):
        module.download_cog('https://example.org/month.cog',path)
def test_polygon_intersection_discards_only_zero_area_boundary_lines():
    from shapely.geometry import box, MultiPolygon
    from scripts.build_basin_precipitation import polygonal_intersection
    source=MultiPolygon([box(0,0,1,1),box(2,0,3,1)])
    basin=box(0,0,2,1)
    assert source.intersection(basin).geom_type=='GeometryCollection'
    result=polygonal_intersection(source,basin)
    assert result.geom_type=='Polygon'
    assert result.equals(box(0,0,1,1))


def test_complete_fraction_remains_exactly_one_with_sparse_geodesic_weights():
    import numpy as np
    from scripts.build_basin_precipitation import zonal_month
    weights=np.random.default_rng(7).uniform(0,1e8,(180,250))
    weights[weights<4e7]=0
    result=zonal_month(np.ones(weights.shape),weights)
    assert result['valid_area_fraction']==1.0
    assert result['valid_area_m2']==result['grid_intersection_area_m2']
