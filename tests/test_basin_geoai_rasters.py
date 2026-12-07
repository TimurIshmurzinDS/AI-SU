import numpy as np
import pytest
from shapely.geometry import box, mapping
from scripts.build_basin_geoai_rasters import summarize, source_url, validate_zones, next_request


def test_missing_pixels_are_excluded_and_reported():
    labels = np.array([[1, 1], [2, 0]])
    values = np.array([[100., -9999], [300., 999.]])
    rows = summarize(values, labels, ['a', 'b'], 'dem', -9999)
    assert rows[0]['valid_fraction'] == 2 / 3
    assert rows[0]['mean_elevation_m'] == 200
    assert rows[1]['valid_fraction'] == .5
    assert rows[1]['missing_grid_area_km2'] == .09


def test_categorical_summary_never_interpolates_or_counts_nodata():
    rows = summarize(np.array([[10, 80], [0, 40]]), np.ones((2, 2), dtype=int), ['a'], 'landcover', 0)
    assert rows[0]['valid_fraction'] == .75
    assert rows[0]['class_grid_area_km2'] == {'10': .09, '40': .09, '80': .09}


def test_public_s3_mapping_preserves_key():
    assert source_url('s3://copernicus-dem-90m/a/b.tif') == 'https://copernicus-dem-90m.s3.amazonaws.com/a/b.tif'


def test_zone_integrity_rejects_duplicate_identity_and_outside_geometry():
    rows = [{'properties':{'HYBAS_ID':i},'geometry':mapping(box(i,0,i+1,1))} for i in range(193)]
    validate_zones(rows,box(0,0,193,1))
    rows[1]['properties']['HYBAS_ID']=0
    with pytest.raises(ValueError,match='193 unique'):
        validate_zones(rows,box(0,0,193,1))
    rows[1]['properties']['HYBAS_ID']=1
    with pytest.raises(ValueError,match='boundary'):
        validate_zones(rows,box(0,0,192,1))


def test_catalog_pagination_requires_trusted_host_and_merges_body():
    link={'href':'https://earth-search.aws.element84.com/v1/search','method':'POST','merge':True,'body':{'next':'abc'}}
    assert next_request(link,{'limit':100})[2]=={'limit':100,'next':'abc'}
    with pytest.raises(ValueError,match='Untrusted'):
        next_request({**link,'href':'https://example.org/search'},{})
