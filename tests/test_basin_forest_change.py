import numpy as np
from scripts.build_basin_forest_change import block_counts

def test_valid_zero_is_retained_and_nodata_separate():
    labels=np.array([[1,1,2,2]],dtype='uint16')
    cover=np.array([[0,60,10,90]],dtype='uint8')
    loss=np.array([[0,25,1,2]],dtype='uint8')
    mask=np.array([[1,1,2,0]],dtype='uint8')
    result=block_counts(labels,cover,loss,mask,2)
    assert result['pixels'].tolist()==[0,2,2]
    assert result['valid'].tolist()==[0,2,1]
    assert result['canopy_sum'].tolist()==[0,60,10]
    assert result['loss'][1,25]==1 and result['loss'][2,1]==1
    assert result['loss'][2,2]==0
