import numpy as np
from scripts.build_basin_modis_et import decode_annual

def test_annual_qc_is_percentage_and_special_classes_are_missing():
    et=np.array([0,40000,65533,65535,2000],dtype='uint16')
    pet=np.array([100,50000,65533,65535,3000],dtype='uint16')
    qc=np.array([0,100,249,255,101],dtype='uint8')
    values=decode_annual(et,pet,qc)
    assert values[0,0]==0 and values[0,1]==4000
    assert values[1,1]==5000 and values[2,1]==100
    assert np.all(values[:,2:]==-9999)

def test_processing_versions_are_selected_explicitly():
    from scripts.build_basin_modis_et import select_latest_versions
    old={'id':'MOD16A3GF.A2014001.h22v04.061.2020000000000'}
    new={'id':'MOD16A3GF.A2014001.h22v04.061.2022000000000'}
    selected,superseded=select_latest_versions([old,new])
    assert selected==[new] and superseded==[old['id']]

def test_source_scale_change_is_rejected():
    import pytest
    from scripts.build_basin_modis_et import validate_metadata
    item={'assets':{k:{'raster:bands':[{'unit':'kg/m^2/year','scale':.1}]} for k in ['ET_500m','PET_500m']}}
    item['assets']['ET_QC_500m']={'raster:bands':[{'unit':'Percent'}]}
    validate_metadata(item)
    item['assets']['ET_500m']['raster:bands'][0]['scale']=1
    with pytest.raises(ValueError):validate_metadata(item)
