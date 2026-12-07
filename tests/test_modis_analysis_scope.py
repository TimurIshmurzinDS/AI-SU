from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
from scripts import build_basin_modis_et as et


def test_new_scope_requires_isolated_output_before_loading(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, 'scripts.basin_analysis_scope', SimpleNamespace(
        load_analysis_scope=lambda *a, **k: pytest.fail('must reject output first')))
    for output in (None, et.ROOT / 'output/basin-coverage/geoai-20261117/modis-annual-et'):
        with pytest.raises(ValueError, match='isolated'):
            et.analysis_scope(Path('new-scope.json'), output)


def test_scope_loader_keeps_dynamic_zones_and_aggregate(monkeypatch, tmp_path):
    expected = dict(scope_id='balkhash-alakol-kz-v1', zone_count=2,
                    zones=[{'properties': {'HYBAS_ID': 2}}, {'properties': {'HYBAS_ID': 1}}],
                    aggregate_id='balkhash-alakol-kz-v1-basin')
    calls = []
    def load(path, **kwargs):
        calls.append(path)
        return expected
    monkeypatch.setitem(sys.modules, 'scripts.basin_analysis_scope', SimpleNamespace(load_analysis_scope=load))
    out = tmp_path / 'new-publication'
    assert et.analysis_scope(Path('scope.json'), out) == expected
    assert calls == [Path('scope.json')]
    assert not out.exists()


def test_existing_new_scope_publication_cannot_be_overwritten(tmp_path):
    with pytest.raises(ValueError, match='isolated'):
        et.analysis_scope(Path('scope.json'), tmp_path)
