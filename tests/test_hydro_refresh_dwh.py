import sys
from pathlib import Path
from copy import deepcopy
import pytest
import json,shutil
from sqlalchemy import select,func
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'AI-For-Energy-parser'))
sys.path.insert(0,str(Path(__file__).resolve().parent))
from src.orchestration import hydro_refresh_dwh as mod
from test_ingest_kazhydromet_hydro_archive import db,row,DOCS

def test_overlapping_refresh_adds_proof_not_duplicate_fact_and_exact_readback(db):
    e,m=db
    with e.begin() as c:mod.loader.ingest(c,DOCS,[row()],'boundary')
    docs=deepcopy(DOCS);docs[0].update(sha256='b'*64,path='refresh/raw/14002.json')
    rows=[dict(row(),raw_response_sha256='b'*64),dict(row('', '2024-01-02'),raw_response_sha256='b'*64)]
    with e.begin() as c:
        result=mod.apply_transaction(c,docs,rows,'boundary')
        assert result['ingestion']['inserted_observations']==1
        assert result['replay']['inserted_observations']==0
        assert result['readback']['verified_observations']==2
    with e.connect() as c:
        assert c.scalar(select(func.count()).select_from(m.tables['fact_observation']))==2
        assert c.scalar(select(func.count()).select_from(m.tables['fact_provenance']))==3
        assert mod.verifier.verify_database(c,DOCS,[row()],'boundary')['verified_observations']==1

def test_conflicting_refresh_rolls_back_all_new_proofs(db):
    e,m=db
    with e.begin() as c:mod.loader.ingest(c,DOCS,[row()],'boundary')
    docs=deepcopy(DOCS);docs[0].update(sha256='b'*64,path='refresh/raw/14002.json')
    with pytest.raises(ValueError,match='Immutable observation conflict'):
        with e.begin() as c:mod.apply_transaction(c,docs,[dict(row('4'),raw_response_sha256='b'*64)],'boundary')
    with e.connect() as c:
        assert c.scalar(select(func.count()).select_from(m.tables['dim_document']))==1
        assert c.scalar(select(m.tables['fact_observation'].c.value_numeric))==0


def test_mixed_scope_refresh_preserves_each_observation_origin_and_replays(db):
    e,m=db
    old=row();new=dict(row('3','2024-01-02'),station_code='14917',scope_status='REVIEWED_WATER_MANAGEMENT_BASIN',raw_response_sha256='b'*64)
    docs=deepcopy(DOCS)+[dict(DOCS[0],station_code='14917',sha256='b'*64,path='raw/14917.json')]
    manifest={'observation_boundaries':{'REVIEWED_CONNECTED_DRAINAGE':'old-boundary','REVIEWED_WATER_MANAGEMENT_BASIN':'new-boundary'},'observation_station_groups':{'14002':'REVIEWED_CONNECTED_DRAINAGE','14917':'REVIEWED_WATER_MANAGEMENT_BASIN'}}
    with e.begin() as c:
        result=mod.apply_transaction(c,docs,[old,new],'new-boundary',manifest)
        assert len(result['observation_scope_groups'])==2
        assert all(g['replay']['inserted_observations']==0 for g in result['observation_scope_groups'])
    with e.connect() as c:
        proof=mod.verify_grouped(c,docs,[old,new],'new-boundary',manifest)
        assert sum(g['verified_observations'] for g in proof['groups'])==2

def test_validate_clean_rejects_fabricated_value_and_unknown_identity():
    expected=[row()]
    assert mod.validate_clean_rows(expected,expected)==expected
    for key,value in [('value','99'),('canonical_entity_id','invented'),('datum','absolute_m')]:
        changed=deepcopy(expected);changed[0][key]=value
        with pytest.raises(ValueError,match='raw source'):mod.validate_clean_rows(changed,expected)

def test_bad_numeric_token_does_not_become_a_valid_missing_observation():
    bad=dict(row(''),source_value='not-a-number')
    with pytest.raises(ValueError,match='Invalid source numeric'):mod.validate_clean_rows([bad],[bad])

@pytest.fixture
def publication(tmp_path,monkeypatch):
    root=tmp_path;folder=root/mod.refresh.NAMESPACE/'fixture';folder.mkdir(parents=True)
    (root/'scripts').mkdir();shutil.copyfile(mod.ROOT/'scripts/acquire_kazhydromet_hydro_history.py',root/'scripts/acquire_kazhydromet_hydro_history.py')
    station={'station_code':'14002','canonical_entity_id':'ent_one','scope_status':'REVIEWED_CONNECTED_DRAINAGE'}
    monkeypatch.setattr(mod.refresh,'reviewed_stations',lambda root,codes,scope=None:([station],'boundary',[]))
    period=['2024-06-01','2024-06-30'];values={name:{'x':{'data':[['14002']*2,['2024-06-01','2024-06-02'],[0,None],['ok','missing']]}} for name in ('table_1','table_2')}
    raw={'source_url':mod.loader.URL,'station_code':'14002','requested_period':period,'request':mod.refresh.station_request('14002',period,True),'frames':['a'+json.dumps(['0|m|'+json.dumps({'values':values})])]}
    mod.refresh.persist_response(folder,'14002',raw,period)
    plan={'source_url':mod.loader.URL,'requested_period':period,'stations':[station],'boundary_sha256':'boundary','reviewed_proofs':[],'adapter_sha256':mod.loader.digest(root/'scripts/acquire_kazhydromet_hydro_history.py')}
    mod.refresh.write_plan(folder,plan);mod.refresh.normalize(folder,plan,project_root=root)
    return root,folder

def test_verified_publication_preserves_source_null_and_zero(publication):
    root,folder=publication;m,docs,rows,proofs=mod.verified_input(folder,root)
    assert len(rows)==4 and sum(r['value']=='' for r in rows)==2
    assert rows[0]['value']=='0.0' and rows[1]['source_flag']=='missing'

def test_rehashed_tampered_csv_cannot_override_raw_values(publication):
    root,folder=publication;p=folder/'normalized/observations.csv';p.write_text(p.read_text().replace(',0.0,',',99.0,'))
    mp=folder/'normalized/manifest.json';m=json.loads(mp.read_text());m['artifacts'][0]['sha256']=mod.loader.digest(p);mp.write_text(json.dumps(m))
    with pytest.raises(ValueError,match='raw source'):mod.verified_input(folder,root)
