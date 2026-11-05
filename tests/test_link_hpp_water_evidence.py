import hashlib
import json

import pytest
from sqlalchemy import create_engine, inspect, text

from scripts.link_hpp_water_evidence import apply_links, link_id


def fixture(tmp_path):
    raw=tmp_path/'source.html';raw.write_text('<p>Plant A uses Reservoir B.</p>',encoding='utf-8')
    source={'source_id':'source-v1','url':'https://example.org/source','sha256':hashlib.sha256(raw.read_bytes()).hexdigest(),'local_path':'source.html'}
    row={'hpp_entity_id':'hpp','water_entity_id':'water','relation_type':'USES_WATER_FROM',
         'source_id':'source-v1','source_locator':'paragraph1','quote':'Plant A uses Reservoir B.',
         'hpp_canonical_name':'Plant A','water_canonical_name':'Reservoir B','water_entity_type':'reservoir',
         'identity_basis':'Explicit reviewed IDs from canonical source records','evidence_chain':[]}
    row['link_id']=link_id(row,source)
    payload={'schema_version':'reviewed-hpp-water-links/v1','sources':[source],'links':[row]}
    db=create_engine('sqlite://')
    with db.begin() as c:
        c.execute(text('CREATE TABLE dim_entity(entity_id TEXT PRIMARY KEY,entity_type TEXT,canonical_name TEXT)'))
        c.execute(text("INSERT INTO dim_entity VALUES ('hpp','hydropower_plant','Plant A'),('water','reservoir','Reservoir B')"))
    return payload,db


def test_dryrun_idempotent_apply_and_immutable_metadata(tmp_path):
    payload,db=fixture(tmp_path)
    assert apply_links(payload,db,root=tmp_path)['links']==1
    assert 'reviewed_hpp_water_link' not in inspect(db).get_table_names()
    apply_links(payload,db,root=tmp_path,apply=True)
    apply_links(payload,db,root=tmp_path,apply=True)
    with db.connect() as c:assert c.execute(text('SELECT count(*) FROM reviewed_hpp_water_link')).scalar_one()==1
    payload['links'][0]['identity_basis']='Changed interpretation'
    with pytest.raises(ValueError,match='immutable'):apply_links(payload,db,root=tmp_path,apply=True)


@pytest.mark.parametrize('mutation',['quote','hash','entity','name','path','chain'])
def test_invalid_evidence_cannot_create_table(tmp_path,mutation):
    payload,db=fixture(tmp_path)
    row=payload['links'][0];source=payload['sources'][0]
    if mutation=='quote':row['quote']='Unsupported statement'
    if mutation=='hash':source['sha256']='0'*64
    if mutation=='entity':row['water_entity_id']='missing'
    if mutation=='name':row['water_canonical_name']='Different reservoir'
    if mutation=='path':source['local_path']='../outside.html'
    if mutation=='chain':row['evidence_chain']=[{'source_id':'source-v1','quote':'Invented chain','source_locator':'paragraph2'}]
    row['link_id']=link_id(row,source)
    with pytest.raises(ValueError):apply_links(payload,db,root=tmp_path,apply=True)
    assert 'reviewed_hpp_water_link' not in inspect(db).get_table_names()
