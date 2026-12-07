from datetime import date
import pytest
from src.orchestration import basin_refresh as refresh


@pytest.mark.parametrize('months',[[],['2024-1'],['2024-13'],['2024-01','2024-01'],['1980-12'],['2026-11'],['2027-01']])
def test_invalid_duplicate_or_unfinished_months_rejected(months):
    with pytest.raises(ValueError):refresh.validate_months(months,today=date(2026,11,18))


def test_month_order_is_canonical():
    assert refresh.validate_months(['2024-02','2024-01'],today=date(2026,11,18))==['2024-01','2024-02']


def test_scope_and_download_authorization():
    with pytest.raises(ValueError):refresh.refresh_chirps(['2024-01'],scope_id='another-basin')
    with pytest.raises(ValueError):refresh.refresh_chirps(['2024-01'],allow_download=True)

def test_scope_manifest_identity_must_match_requested_scope():
    manifest=refresh.PROJECT/'data/assessment_context/balkhash-alakol-kz-scope.json'
    with pytest.raises(ValueError,match='scope'):
        refresh.refresh_chirps(['2024-01'],scope_id='another-basin',scope_manifest=manifest)

def test_new_scope_plan_binds_reviewed_geometry_and_distinct_period():
    import json
    manifest=refresh.PROJECT/'data/assessment_context/balkhash-alakol-kz-scope.json'
    a=refresh.refresh_chirps(['2024-01'],scope_id='balkhash-alakol-kz-v1',scope_manifest=manifest)
    b=refresh.refresh_chirps(['2024-02'],scope_id='balkhash-alakol-kz-v1',scope_manifest=manifest)
    assert a['status']==b['status']=='PLANNED'
    assert a['refresh_output_directory']!=b['refresh_output_directory']
    request=json.loads((refresh.Path(a['refresh_output_directory'])/'request.json').read_text(encoding='utf8'))
    assert request['scope_id']=='balkhash-alakol-kz-v1'
    assert request['inputs']['scope_definition']['sha256']==refresh.file_sha(manifest)
    assert request['inputs']['zones']['path'].endswith('analytical-zones.geojson')


def test_new_periods_are_isolated_and_plan_does_not_execute():
    first=refresh.refresh_chirps(['2024-01'])
    second=refresh.refresh_chirps(['2024-02'])
    assert first['status']==second['status']=='PLANNED'
    assert first['refresh_output_directory']!=second['refresh_output_directory']
    assert first['destination']=='LOCAL_VERSIONED_PUBLICATION_NOT_DWH'


def test_modified_boundary_under_same_scope_is_rejected(monkeypatch):
    original=refresh.file_sha
    monkeypatch.setattr(refresh,'file_sha',lambda p:'a'*64 if p.name=='ili_balkhash_connected_basin.geojson' else original(p))
    with pytest.raises(ValueError,match='boundary'):
        refresh.refresh_chirps(['2024-01'])


def test_modified_zone_inventory_under_same_scope_is_rejected(monkeypatch):
    original=refresh.file_sha
    monkeypatch.setattr(refresh,'file_sha',lambda p:'a'*64 if p.name=='ili-balkhash-connected-subbasins-l7.geojson' else original(p))
    with pytest.raises(ValueError,match='zone'):
        refresh.refresh_chirps(['2024-01'])
