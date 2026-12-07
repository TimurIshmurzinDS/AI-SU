import hashlib
import json
from pathlib import Path

import pytest

from scripts.verify_cleaning_manifest_set import verify_set


def test_repeated_artifact_counted_once_and_no_mixed_record_total(tmp_path):
    data = tmp_path / 'data.jsonl'
    data.write_text('{}\n', encoding='utf-8')
    proof = {'path': 'data.jsonl', 'sha256': hashlib.sha256(data.read_bytes()).hexdigest()}
    manifests = []
    for name in ('a', 'b'):
        path = tmp_path / (name + '.json')
        path.write_text(json.dumps({'artifacts': [proof], 'records': 10}), encoding='utf-8')
        manifests.append(path)
    result = verify_set(tmp_path, manifests)
    assert result['unique_artifact_bytes'] == data.stat().st_size
    assert result['unique_artifacts'] == 1
    assert result['datasets'][0]['declared_counts'] == {'records': 10}
    assert 'total_records' not in result


def test_local_name_resolves_in_manifest_folder_and_hash_mismatch_fails(tmp_path):
    folder = tmp_path / 'dataset'
    folder.mkdir()
    (folder / 'data.jsonl').write_text('wrong', encoding='utf-8')
    manifest = folder / 'manifest.json'
    manifest.write_text(json.dumps({'artifacts': [{'name': 'data.jsonl', 'sha256': '0' * 64}]}))
    with pytest.raises(ValueError, match='SHA mismatch'):
        verify_set(tmp_path, [manifest])


def test_workspace_escape_fails_before_read(tmp_path):
    manifest = tmp_path / 'manifest.json'
    manifest.write_text(json.dumps({'artifacts': [{'path': '../outside', 'sha256': '0' * 64}]}))
    with pytest.raises(ValueError, match='escapes workspace'):
        verify_set(tmp_path, [manifest])
