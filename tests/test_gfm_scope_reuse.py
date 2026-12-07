import hashlib
import pytest
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'AI-For-Energy-parser'))
from scripts.acquire_gfm_basin_month import reusable_sources


def test_native_archive_reuse_requires_exact_provider_and_hash(tmp_path):
    p=tmp_path/'native.tif';p.write_bytes(b'original')
    item={'id':'scene','assets':{'band':{'href':'https://data.eodc.eu/file'}}}
    proof={'item_id':'scene','band':'band','source_url':'https://data.eodc.eu/file','path':'native.tif','sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
    assert reusable_sources([item],[proof],root=tmp_path)=={('scene','band'):proof}
    p.write_bytes(b'changed')
    with pytest.raises(ValueError,match='proof'):reusable_sources([item],[proof],root=tmp_path)


def test_other_scene_not_reused_and_changed_url_rejected(tmp_path):
    proof={'item_id':'different','band':'band','source_url':'https://data.eodc.eu/file'}
    assert reusable_sources([{'id':'scene','assets':{}}],[proof],root=tmp_path)=={}
    proof['item_id']='scene'
    with pytest.raises(ValueError,match='identity'):
        reusable_sources([{'id':'scene','assets':{'band':{'href':'https://data.eodc.eu/new'}}}],[proof],root=tmp_path)

def test_refresh_scope_uses_new_catalog_and_geometry():
    from src.orchestration.gfm_refresh import refresh_geometry
    scope=refresh_geometry('data/assessment_context/balkhash-alakol-kz-scope.json')
    assert scope['scope_id']=='balkhash-alakol-kz-v1'
    assert scope['zone_count']==218
    assert scope['zone_ids'][-1]=='balkhash-alakol-kz-v1:management-residual'
