import hashlib
import json
from pathlib import Path
import pytest
from scripts.publish_basin_hf import safe_file, verify_remote_entry


def test_package_path_cannot_escape(tmp_path):
    with pytest.raises(ValueError): safe_file(tmp_path,'../secret')
    with pytest.raises(ValueError): safe_file(tmp_path,str(tmp_path.parent/'secret'))


def test_remote_lfs_checksum_and_size(tmp_path):
    p=tmp_path/'a';p.write_bytes(b'content')
    class Entry:
        size=7
        lfs={'sha256':hashlib.sha256(b'content').hexdigest()}
        blob_id=None
    assert verify_remote_entry(p,Entry())=='LFS_SHA256'
    Entry.lfs={'sha256':'0'*64}
    with pytest.raises(ValueError): verify_remote_entry(p,Entry())


def test_remote_git_blob_checksum(tmp_path):
    p=tmp_path/'a';p.write_bytes(b'content')
    class Entry:
        size=7
        lfs=None
        blob_id=hashlib.sha1(b'blob 7\0content').hexdigest()
    assert verify_remote_entry(p,Entry())=='GIT_BLOB_SHA1'
