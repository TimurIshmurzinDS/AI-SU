import json
import pytest
from sqlalchemy import create_engine,MetaData,Table,Column,Text,JSON,select
from scripts.ingest_china_hydropower import ingest_records,spatial_candidates,publish_registry

def test_additive_replay_preserves_existing_entity_and_has_no_observation_writes():
    e=create_engine('sqlite://');m=MetaData()
    ent=Table('dim_entity',m,Column('entity_id',Text,primary_key=True),Column('entity_type',Text),Column('canonical_name',Text),Column('normalized_name',Text),Column('metadata',JSON))
    Table('bridge_entity_alias',m,*[Column(n,Text,primary_key=n=='alias_id') for n in ['alias_id','entity_id','alias','normalized_alias','source_id','asset_id']],Column('metadata',JSON))
    m.create_all(e)
    old={'entity_id':'old','entity_type':'hydropower_plant','canonical_name':'Existing','normalized_name':'existing','metadata':{'capacity':240.4}}
    with e.begin() as c:c.execute(ent.insert(),old)
    new={**old,'entity_id':'new','canonical_name':'New','normalized_name':'new','metadata':{'status_source_snapshot':'announced'}}
    records=[{'mode':'REUSE','row':old},{'mode':'NEW','row':new}]
    assert ingest_records(records,[],e,apply=False)['pending_entities']==1
    assert ingest_records(records,[],e,apply=True)['inserted_entities']==1
    assert ingest_records(records,[],e,apply=True)['inserted_entities']==0
    with e.connect() as c:assert dict(c.execute(select(ent).where(ent.c.entity_id=='old')).mappings().one())==old
    bad=[{'mode':'NEW','row':{**new,'canonical_name':'Changed'}}]
    with pytest.raises(ValueError):ingest_records(bad,[],e,apply=True)

def test_approximate_or_announced_points_never_become_physical_geometry():
    def f(accuracy,status):return {'properties':{'location_accuracy_source':accuracy,'status_source_snapshot':status}}
    assert spatial_candidates([f('exact','operating'),f('approximate','operating'),f('exact','announced')])==[f('exact','operating')]
    existing=f('exact','operating');existing['properties']['canonical_entity_id']='already-reviewed'
    assert spatial_candidates([existing])==[]


def test_registry_publication_is_additive_and_replay_safe(tmp_path):
    p=tmp_path/'entities.jsonl';old=b'{"entity_id":"old","canonical_name":"Existing"}\n';p.write_bytes(old)
    row={'entity_id':'new','canonical_name':'New','metadata':{'name_local':'Local'}}
    records=[{'mode':'NEW','row':row},{'mode':'REUSE','row':{'entity_id':'old'}}]
    assert publish_registry(records,p)==1
    assert p.read_bytes().startswith(old)
    assert publish_registry(records,p)==0
    assert len(p.read_text(encoding='utf8').splitlines())==2
    with pytest.raises(ValueError):publish_registry([{'mode':'NEW','row':{**row,'canonical_name':'Changed'}}],p)
