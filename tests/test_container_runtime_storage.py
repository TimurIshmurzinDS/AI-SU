from pathlib import Path
import pytest
from scripts.container_runtime import prepare_storage

def test_existing_volume_acquires_missing_targets_without_losing_files(tmp_path):
    (tmp_path/'artifacts').mkdir();existing=tmp_path/'artifacts'/'keep.json';existing.write_text('preserved')
    prepare_storage(tmp_path)
    assert all((tmp_path/p).is_dir() for p in ['eo','derived_gis','parser','artifacts','forecast'])
    assert existing.read_text()=='preserved'
    prepare_storage(tmp_path);assert existing.read_text()=='preserved'

def test_conflicting_file_is_not_removed(tmp_path):
    (tmp_path/'eo').write_text('keep')
    with pytest.raises(FileExistsError):prepare_storage(tmp_path)
    assert (tmp_path/'eo').read_text()=='keep'
