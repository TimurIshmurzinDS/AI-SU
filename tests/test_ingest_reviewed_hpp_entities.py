import hashlib
import json

import pytest
from sqlalchemy import create_engine,text

from scripts.ingest_reviewed_hpp_entities import register_entities, stable_entity_id


def fixture(tmp_path):
    path=tmp_path/'owner.html';path.write_text('<p>Cascade on River A</p>',encoding='utf-8')
    key='operator:cascade'
    entry={'entity_id':stable_entity_id(key),'identity_key':key,'canonical_name':'Cascade A',
        'entity_type':'hydropower_plant','facility_scope':'CASCADE_AGGREGATE',
        'proofs':[{'url':'https://example.org/owner','local_path':'owner.html',
                  'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'quote':'Cascade on River A','locator':'paragraph'}]}
    db=create_engine('sqlite://')
    with db.begin() as c:
        c.execute(text('CREATE TABLE dim_entity(entity_id TEXT PRIMARY KEY,entity_type TEXT,canonical_name TEXT,normalized_name TEXT,metadata TEXT)'))
    return {'schema_version':'reviewed-pilot-hpp-entities/v1','entities':[entry]},db


def test_dryrun_then_repeat_registration_preserves_identity(tmp_path):
    payload,db=fixture(tmp_path)
    register_entities(payload,db,root=tmp_path)
    with db.connect() as c:assert c.execute(text('SELECT count(*) FROM dim_entity')).scalar_one()==0
    register_entities(payload,db,root=tmp_path,apply=True)
    register_entities(payload,db,root=tmp_path,apply=True)
    with db.connect() as c:
        row=c.execute(text('SELECT * FROM dim_entity')).mappings().one()
        assert json.loads(row['metadata'])['facility_scope']=='CASCADE_AGGREGATE'
    payload['entities'][0]['canonical_name']='Conflicting name'
    with pytest.raises(ValueError,match='identity conflict'):register_entities(payload,db,root=tmp_path,apply=True)


def test_unverified_source_cannot_add_entity(tmp_path):
    payload,db=fixture(tmp_path)
    payload['entities'][0]['proofs'][0]['quote']='Not in original'
    with pytest.raises(ValueError,match='quote'):register_entities(payload,db,root=tmp_path,apply=True)
    with db.connect() as c:assert c.execute(text('SELECT count(*) FROM dim_entity')).scalar_one()==0


def test_reviewed_chinese_plant_retains_country_without_kazakhstan_bridge(tmp_path):
    payload,db=fixture(tmp_path)
    payload['entities'][0].update(facility_scope='INDIVIDUAL_PLANT',country_code='CN')
    register_entities(payload,db,root=tmp_path,apply=True)
    with db.connect() as c:
        metadata=json.loads(c.execute(text('SELECT metadata FROM dim_entity')).scalar_one())
    assert metadata['country_code']=='CN'
    assert metadata['facility_scope']=='INDIVIDUAL_PLANT'


def test_registered_provenance_and_country_cannot_be_silently_replaced(tmp_path):
    payload,db=fixture(tmp_path)
    payload['entities'][0]['country_code']='CN'
    register_entities(payload,db,root=tmp_path,apply=True)
    payload['entities'][0]['country_code']='KZ'
    with pytest.raises(ValueError,match='identity conflict'):register_entities(payload,db,root=tmp_path,apply=True)
    payload['entities'][0]['country_code']='CN'
    payload['entities'][0]['proofs'][0]['quote']='River A'
    with pytest.raises(ValueError,match='identity conflict'):register_entities(payload,db,root=tmp_path,apply=True)


def test_registration_refuses_tampered_source_archive(tmp_path):
    payload,db=fixture(tmp_path)
    (tmp_path/'owner.html').write_text('changed',encoding='utf-8')
    with pytest.raises(ValueError,match='checksum'):register_entities(payload,db,root=tmp_path,apply=True)
    with db.connect() as c:assert c.execute(text('SELECT count(*) FROM dim_entity')).scalar_one()==0
