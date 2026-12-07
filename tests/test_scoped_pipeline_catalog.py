import pytest
from scripts.scoped_water_energy_catalog import refresh_contract, checked_path, pipeline_id

def test_all_eleven_refresh_contracts_bind_kazakhstan_scope_without_network_default():
    families=['chirps','hydro','climate','jrc','gdo','gfm','modis_et','modis_snow','esri','hls','landsat']
    for family in families:
        contract=refresh_contract(family,'data/scope.json')
        assert '--scope-manifest data/scope.json' in contract['arguments_template']
        assert '--apply' not in contract['arguments_template']
        assert contract['network_requires_explicit_opt_in'] is True
    assert '--scope balkhash-alakol-kz-v1' in refresh_contract('chirps','data/scope.json')['arguments_template']
    with pytest.raises(ValueError):refresh_contract('china_hpp','data/scope.json')

def test_catalog_proofs_cannot_escape_workspace(tmp_path):
    with pytest.raises(ValueError):checked_path('../outside',root=tmp_path)

def test_pipeline_state_identity_is_scope_qualified():
    assert pipeline_id('modis_et')=='balkhash-alakol-kz-v1.modis_et'
    assert pipeline_id('modis_et')!='modis_et'

def test_refresh_outputs_are_project_relative_and_hydro_ingest_uses_pinned_request_scope():
    for family in ['hydro','climate','gdo','modis_et','modis_snow','hls','landsat']:
        c=refresh_contract(family,'data/scope.json')
        assert '--output AI-For-Energy-parser/storage/orchestration/' in c['arguments_template']
    assert refresh_contract('hydro','data/scope.json')['follow_up']=='basin-hydro-ingest --run-folder SAME --apply'
