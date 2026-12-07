from pathlib import Path
import pytest
from src.orchestration import kazhydromet_hydro_refresh as refresh

def test_explicit_management_scope_admits_exact_alakol_code_without_changing_legacy():
    root=Path(__file__).resolve().parents[2]
    with pytest.raises(ValueError):refresh.reviewed_stations(root,['14917'])
    selected,boundary,proofs=refresh.reviewed_stations(root,['14917','14002'],scope_manifest=root/'data/assessment_context/balkhash-alakol-kz-scope.json')
    bycode={s['station_code']:s for s in selected}
    assert bycode['14917']['scope_status']=='REVIEWED_WATER_MANAGEMENT_BASIN'
    assert bycode['14002']['scope_status']=='REVIEWED_CONNECTED_DRAINAGE'
    assert boundary=='dd5f71f927ac475b4f8226d733472f6297193f067de0d42b5326269ea0513d51'
    assert any(p['path'].endswith('balkhash-alakol-kz-scope.json') for p in proofs)
