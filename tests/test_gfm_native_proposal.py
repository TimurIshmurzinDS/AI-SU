from affine import Affine
from shapely.geometry import box
from scripts.propose_gfm_native_supplement import cell_overlap

def test_boundary_cell_area_is_clipped_not_full_pixel():
    grid=Affine(20,0,0,0,-20,20)
    area=cell_overlap(0,0,grid,box(5,0,20,20),lambda x,y:(x,y))
    assert area==300
