import numpy as np
from scripts.build_basin_water_indices import mndwi,select_scenes

def test_native_qa_warp_preserves_zero_and_one_and_ignores_averaged_overviews(tmp_path):
    import rasterio
    from rasterio.transform import from_origin
    from scripts.build_basin_water_indices import native_sample
    path=tmp_path/'qa.tif'
    values=np.tile(np.array([0,1,64,128],dtype='uint16'),(4,1))
    grid=from_origin(0,4,1,1)
    with rasterio.open(path,'w',driver='GTiff',width=4,height=4,count=1,dtype='uint16',crs='EPSG:6933',transform=grid,nodata=0) as dst:
        dst.write(values,1);dst.build_overviews([2],rasterio.enums.Resampling.average)
    actual=native_sample(path,(4,4),grid,True)
    assert np.array_equal(actual,values)
    coarse=native_sample(path,(2,2),from_origin(0,4,2,2),True)
    assert np.array_equal(coarse,values[1::2,1::2])

def test_landsat_offset_and_qa_are_applied_before_ratio():
    green=np.array([20000,20000,20000,20000,0],dtype='uint16');swir=np.full(5,12000,dtype='uint16')
    qa=np.array([64,8,64,64,64],dtype='uint16');sat=np.array([0,0,32,0,0],dtype='uint16');aero=np.array([66,66,66,194,66],dtype='uint8')
    index,valid=mndwi('landsat',green,swir,qa,sat,aero)
    assert valid.tolist()==[True,False,False,False,False]
    assert np.isclose(index[0],(.35-.13)/(.35+.13))
    assert np.isnan(index[~valid]).all()

def test_hls_water_flag_is_allowed_but_cloud_snow_aerosol_and_fill_are_not():
    qa=np.array([32,2,4,8,16,128,255,32],dtype='uint8')
    g=np.array([2000]*7+[-9999],dtype='int16');s=np.full(8,1000,dtype='int16')
    index,valid=mndwi('hls',g,s,qa)
    assert valid.tolist()==[True]+[False]*7
    assert np.isclose(index[0],1/3)

def test_negative_reflectance_zero_denominator_and_invalid_aerosol_are_missing():
    index,valid=mndwi('landsat',np.array([5000,7273,20000]),np.array([9000,7273,12000]),np.array([64]*3),np.array([0]*3),np.array([66,0,98]))
    assert not valid.any()

def test_scene_selection_is_deterministic_per_tile_with_cloud_priority():
    def item(name,tile,cloud):return {'id':name,'assets':{b:{} for b in ['green','swir16','qa_pixel','qa_radsat','qa_aerosol']},'properties':{'platform':'landsat-8','grid:code':tile,'eo:cloud_cover':cloud,'datetime':'2024-07-01T00:00:00Z'}}
    items=[item('z','WRS2-1',30),item('b','WRS2-1',2),item('a','WRS2-1',2),item('c','WRS2-2',0)]
    assert [i['id'] for i in select_scenes(items,'landsat')]==['c','a']
