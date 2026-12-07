from scripts.build_basin_geoai_rgb import select_scenes


def test_prefers_complete_scene_before_lowest_cloud():
    def scene(identifier,cloud,nodata):
        return {'id':identifier,'properties':{'grid:code':'MGRS-A','eo:cloud_cover':cloud,'s2:nodata_pixel_percentage':nodata,'datetime':'2024-06-01'},'assets':{'visual':{'href':'https://example.test/TCI.tif'}}}
    assert select_scenes([scene('partial',0,60),scene('full',3,0)])[0]['id']=='full'


def test_one_per_tile_and_deterministic_ties():
    a={'id':'a','properties':{'grid:code':'A','datetime':'2024-06-01'},'assets':{'visual':{}}}
    b={**a,'id':'b'}
    assert [x['id'] for x in select_scenes([b,a])]==['a']
