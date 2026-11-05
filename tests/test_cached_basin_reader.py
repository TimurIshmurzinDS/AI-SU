import hashlib,json
import pytest
from scripts.cached_basin_reader import cached_band


def test_cache_requires_original_url_and_full_file_hash(tmp_path,monkeypatch):
    href='https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs/scene/B03.tif'
    folder=tmp_path/'scene';folder.mkdir()
    path=folder/'green.tif';path.write_bytes(b'pixels')
    meta={'url':href,'sha256':hashlib.sha256(b'pixels').hexdigest(),'bytes':6}
    path.with_suffix('.json').write_text(json.dumps(meta))
    assert cached_band(href,'scene','green',tmp_path)==path
    path.write_bytes(b'changed')
    with pytest.raises(ValueError):cached_band(href,'scene','green',tmp_path)


def test_untrusted_sources_and_path_escape_are_rejected(tmp_path):
    with pytest.raises(ValueError):cached_band('https://localhost/private','scene','green',tmp_path)
    with pytest.raises(ValueError):cached_band('https://sentinel-cogs.s3.us-west-2.amazonaws.com/a','../scene','green',tmp_path)
