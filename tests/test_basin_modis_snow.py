import numpy as np
from scripts.build_basin_modis_snow import snow_stats

def test_clouds_water_and_missing_are_not_snow_free_land():
    s=snow_stats(np.array([200,25,50,37,100,255,65535],dtype='uint16'))
    assert s['snow_fraction_of_observed_land']==.5
    assert s['observed_land_pixels']==2 and s['cloud_pixels']==1
    assert s['lake_ice_pixels']==1 and s['source_footprint_pixels']==6
