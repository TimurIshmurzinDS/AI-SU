from copy import deepcopy
from datetime import date
import pytest
from sqlalchemy import create_engine,MetaData,Table,Column,String,Float,Date,JSON,select,func
from scripts.ingest_kazhydromet_hydro_archive import ingest,observation_payload

@pytest.fixture
def db():
    e=create_engine('sqlite://');m=MetaData()
    Table('dim_source',m,Column('source_id',String,primary_key=True),Column('source_name',String,unique=True),Column('source_type',String),Column('base_url',String),Column('metadata',JSON))
    Table('dim_parameter',m,Column('parameter_id',String,primary_key=True),Column('domain',String),Column('parameter_name',String),Column('canonical_unit',String),Column('value_type',String),Column('metadata',JSON))
    Table('dim_entity',m,Column('entity_id',String,primary_key=True),Column('entity_type',String))
    Table('dim_document',m,*[Column(k,String,primary_key=k=='asset_id') for k in ['asset_id','source_id','original_filename','source_url','detected_format','detected_mime_type','sha256','bronze_path']],Column('metadata',JSON))
    Table('fact_observation',m,Column('canonical_fact_id',String,primary_key=True),Column('entity_id',String),Column('parameter_id',String),Column('observation_date',Date),Column('value_numeric',Float),Column('value_text',String),Column('value_json',JSON),Column('unit',String),Column('domain',String),Column('canonical_metadata',JSON))
    Table('fact_provenance',m,Column('canonical_fact_id',String,primary_key=True),Column('asset_id',String,primary_key=True),Column('evidence_id',String,primary_key=True),Column('source_id',String),Column('validation_score',Float),Column('metadata',JSON))
    m.create_all(e)
    with e.begin() as c:
        c.execute(m.tables['dim_entity'].insert(),{'entity_id':'ent_one','entity_type':'hydrological_station'})
        c.execute(m.tables['dim_parameter'].insert(),{'parameter_id':'existing-level','domain':'hydrology','parameter_name':'water_level','canonical_unit':'cm','value_type':'numeric','metadata':{}})
    return e,m

def row(value='0',day='2024-01-01'):
    return dict(station_code='14002',date=day,parameter='water_level',value=value,source_value=value,source_flag='*',unit='cm',datum='local_station_zero',scope_status='REVIEWED_CONNECTED_DRAINAGE',canonical_entity_id='ent_one',raw_response_sha256='a'*64)

DOCS=[dict(station_code='14002',sha256='a'*64,path='raw/14002.json',source_url='http://ecodata.kz:3838/app_hydro/')]

def test_real_tables_insert_idempotently_keep_null_and_reuse_parameter(db):
    e,m=db;rows=[row(),row('', '2024-01-02')]
    with e.begin() as c:first=ingest(c,DOCS,iter(rows),'boundary')
    with e.begin() as c:second=ingest(c,DOCS,iter(rows),'boundary')
    assert first['inserted_observations']==2 and second['inserted_observations']==0
    with e.connect() as c:
        facts=c.execute(select(m.tables['fact_observation']).order_by(m.tables['fact_observation'].c.observation_date)).mappings().all()
        assert facts[0]['value_numeric']==0 and facts[1]['value_numeric'] is None
        assert facts[1]['canonical_metadata']['source_missing'] is True
        assert facts[0]['parameter_id']=='existing-level'
        assert facts[0]['canonical_metadata']['datum']=='local_station_zero'
        assert c.scalar(select(func.count()).select_from(m.tables['fact_provenance']))==2

def test_changed_value_refuses_overwrite_and_preserves_existing(db):
    e,m=db
    with e.begin() as c:ingest(c,DOCS,iter([row()]),'boundary')
    with pytest.raises(ValueError,match='Immutable observation conflict'):
        with e.begin() as c:ingest(c,DOCS,iter([row('20')]),'boundary')
    with e.connect() as c:assert c.scalar(select(m.tables['fact_observation'].c.value_numeric))==0

def test_unreviewed_scope_and_wrong_station_entity_refused(db):
    outside=row();outside['scope_status']='UNRESOLVED'
    assert observation_payload(outside,{'water_level':'p'},'boundary') is None
    e,m=db;bad=row();bad['canonical_entity_id']='unknown'
    with pytest.raises(ValueError,match='Unknown canonical hydrological station'):
        with e.begin() as c:ingest(c,DOCS,iter([bad]),'boundary')
    with e.connect() as c:assert c.scalar(select(func.count()).select_from(m.tables['fact_observation']))==0

def test_legacy_source_fact_is_preserved_and_not_silently_merged(db):
    e,m=db
    legacy={'canonical_fact_id':'legacy','entity_id':'ent_one','parameter_id':'existing-level',
            'observation_date':date(2024,1,1),'value_numeric':123,'unit':'cm','domain':'hydrology',
            'canonical_metadata':{'origin':'earlier-independent-publication'}}
    with e.begin() as c:
        c.execute(m.tables['fact_observation'].insert(),legacy)
        ingest(c,DOCS,iter([row()]),'boundary')
    with e.connect() as c:
        actual=c.execute(select(m.tables['fact_observation']).where(m.tables['fact_observation'].c.canonical_fact_id=='legacy')).mappings().one()
        assert all(actual[k]==v for k,v in legacy.items())
        assert c.scalar(select(func.count()).select_from(m.tables['fact_observation']))==2


@pytest.mark.parametrize('mutation',['missing','value','proof'])
def test_management_extension_exact_readback_rejects_mutations(db,mutation):
    from scripts.ingest_balkhash_alakol_hydro import verify,SCOPE
    e,m=db;sample=row('');sample['scope_status']='REVIEWED_WATER_MANAGEMENT_BASIN'
    with e.begin() as c:
        ingest(c,DOCS,iter([sample]),'boundary',reviewed_scope=SCOPE)
        assert verify(c,DOCS,iter([sample]),'boundary')=={'exact_observations':1,'exact_provenance':1,'source_nulls':1}
        if mutation=='missing':c.execute(m.tables['fact_observation'].delete())
        elif mutation=='value':c.execute(m.tables['fact_observation'].update().values(value_numeric=0))
        else:c.execute(m.tables['fact_provenance'].update().values(metadata={'wrong':'proof'}))
        with pytest.raises(ValueError,match='readback mismatch'):verify(c,DOCS,iter([sample]),'boundary')
