import geopandas as gpd
import pytest
from shapely.geometry import box
from scripts import package_basin_continuation as package


def fixture_package(tmp_path, change=None):
    zones = gpd.GeoDataFrame({'HYBAS_ID': [1, 2]}, geometry=[box(0, 0, 1, 1), box(1, 0, 2, 1)], crs=4326)
    records = [{'zone_id': '1', 'hls_valid_fraction': 0.8, 'count': 0},
               {'zone_id': '2', 'hls_valid_fraction': 0.0, 'count': 2}]
    frame = gpd.GeoDataFrame(records, geometry=zones.geometry, crs=zones.crs)
    if change:
        change(frame)
    path = tmp_path / 'test.gpkg'
    frame.to_file(path, layer='water_energy_coverage_l7', driver='GPKG')
    return path, records, zones


def test_readback_accepts_exact_values_and_geometry(tmp_path):
    path, records, zones = fixture_package(tmp_path)
    assert package.verify_coverage_readback(path, records, zones) == 2


@pytest.mark.parametrize('change', [
    lambda f: f.__setitem__('hls_valid_fraction', [0.79, 0.0]),
    lambda f: f.__setitem__('zone_id', ['1', '1']),
    lambda f: f.__setitem__('geometry', [box(0, 0, 0.9, 1), box(1, 0, 2, 1)]),
])
def test_readback_rejects_stale_values_duplicate_ids_and_geometry(tmp_path, change):
    path, records, zones = fixture_package(tmp_path, change)
    with pytest.raises(ValueError):
        package.verify_coverage_readback(path, records, zones)
