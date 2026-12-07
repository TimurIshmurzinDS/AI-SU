import hashlib,json
import pytest
from scripts import build_basin_water_indices as kernel


def test_native_reuse_is_exact_and_needs_no_network(tmp_path,monkeypatch):
    monkeypatch.setattr(kernel,'ROOT',tmp_path)
    monkeypatch.setattr(kernel,'STORE',tmp_path/'new')
    source=tmp_path/'archive/hls/scene/Fmask.tif';source.parent.mkdir(parents=True)
    source.write_bytes(b'original native source')
    proof={'path':source.relative_to(tmp_path).as_posix(),'source_url':'https://example.org/qa.tif',
           'item_id':'scene','band':'Fmask','bytes':source.stat().st_size,'sha256':hashlib.sha256(source.read_bytes()).hexdigest()}
    source.with_suffix('.source.json').write_text(json.dumps(proof),encoding='utf8')
    item={'id':'scene','assets':{'Fmask':{'href':proof['source_url']}}}
    actual,record=kernel.download_asset(item,'Fmask','hls',allow_download=False,reuse_roots=[tmp_path/'archive'])
    assert actual==source and record==proof
    assert not (tmp_path/'new').exists()
    source.write_bytes(b'altered source')
    with pytest.raises(ValueError,match='Reusable native source mismatch'):
        kernel.download_asset(item,'Fmask','hls',allow_download=False,reuse_roots=[tmp_path/'archive'])
