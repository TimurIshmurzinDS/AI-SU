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


def test_inventory_includes_new_basin_jobs_and_reports(tmp_path):
    from scripts.publish_basin_hf import inventory,RESOURCE_DATA
    for name in RESOURCE_DATA:
        p=tmp_path/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('{}')
    data=tmp_path/'data/assessment_context';data.mkdir(parents=True)
    (data/'ili_balkhash_satellite_manifest.json').write_text(json.dumps({'jobs':[]}))
    (data/'ili_balkhash_basin_satellite_manifest.json').write_text(json.dumps({'jobs':[{'job_id':'open-s2-'+'a'*24}]}))
    job=tmp_path/('AI-For-Energy-parser/storage/eo/full_extent/open-s2-'+'a'*24)
    job.mkdir(parents=True);(job/'mask.tif').write_bytes(b'pixel')
    report=tmp_path/'docs/reports/2026-11-05-basin-acceptance.json'
    report.parent.mkdir(parents=True);report.write_text('{}')
    rows,missing=inventory(tmp_path)
    names={r['path'] for r in rows}
    assert job.joinpath('mask.tif').relative_to(tmp_path).as_posix() in names
    assert report.relative_to(tmp_path).as_posix() in names
    assert missing==[]
