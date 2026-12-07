import pytest
from scripts.ingest_balkhash_alakol_scope import reviewed_point_member, immutable_rows
from shapely.geometry import box
from sqlalchemy import create_engine,MetaData,Table,Column,Text,JSON,select

def test_point_membership_requires_inside_country_scope_and_not_china():
    m={'entity_id':'e','country':'Kazakhstan','evidence':{'longitude':75,'latitude':45}}
    assert reviewed_point_member(m,box(74,44,76,46),'a'*64)
    assert reviewed_point_member({**m,'country':'China'},box(74,44,76,46),'a'*64) is None
    assert reviewed_point_member(m,box(80,44,82,46),'a'*64) is None
    assert reviewed_point_member({**m,'evidence':{}},box(74,44,76,46),'a'*64) is None

def test_additive_scope_rows_replay_and_conflict():
    db=create_engine('sqlite://');md=MetaData()
    t=Table('t',md,Column('scope_id',Text,primary_key=True),Column('id',Text,primary_key=True),Column('proof',JSON))
    md.create_all(db)
    with db.begin() as c:
        c.execute(t.insert(),{'scope_id':'old','id':'a','proof':{'v':1}})
        row={'scope_id':'new','id':'a','proof':{'v':2}}
        assert immutable_rows(c,t,[row],'new',['id'])==1
        assert immutable_rows(c,t,[row],'new',['id'])==0
        with pytest.raises(ValueError,match='Immutable'):
            immutable_rows(c,t,[{**row,'proof':{'v':3}}],'new',['id'])
        assert c.execute(select(t.c.proof).where(t.c.scope_id=='old')).scalar_one()=={'v':1}
