import json
import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from scripts.build_scope_chirps import crop_verified_source

def test_native_window_crops_new_bounds_and_rejects_changed_source(tmp_path):
    source=tmp_path/'native.tif'
    with rasterio.open(source,'w',driver='GTiff',height=4,width=4,count=1,dtype='float32',crs='EPSG:4326',transform=from_origin(70,46,.05,.05))as dst:dst.write(np.arange(16,dtype='float32').reshape(4,4),1)
    import hashlib
    proof={'month':'2024-01','source_url':'https://example.org/native.tif','complete_source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'retrieved_at':'2024-02-01'}
    p,meta=crop_verified_source(source,proof,(70.05,45.85,70.15,45.95),tmp_path/'windows',root=tmp_path)
    with rasterio.open(p)as src:
        assert src.res==(.05,.05)
        assert src.read(1)[0,0]==5
    assert meta['complete_source_archive_path']=='native.tif'
    before=p.read_bytes();assert crop_verified_source(source,proof,(70.05,45.85,70.15,45.95),tmp_path/'windows',root=tmp_path)[0].read_bytes()==before
    source.write_bytes(b'changed')
    with pytest.raises(ValueError,match='checksum'):crop_verified_source(source,proof,(70.05,45.85,70.15,45.95),tmp_path/'windows',root=tmp_path)
