import json

from sqlalchemy import text

from backend.analytics.test_assessment_evidence import db
from backend.analytics.pilot_service import pilot_inventory, SCOPE_NAME


def test_pilot_membership_is_exact_not_name_similarity(db,monkeypatch):
    import backend.analytics.pilot_service as module
    monkeypatch.setattr(module,'_source_memberships',lambda: {})
    with db.begin() as c:
        c.execute(text('CREATE TABLE bridge_hydro_scope_entity(entity_id text,scope_name text)'))
        c.execute(text('INSERT INTO bridge_hydro_scope_entity VALUES (:id,:scope)'),{'id':'hpp1','scope':SCOPE_NAME})
        c.execute(text("INSERT INTO dim_entity VALUES ('outside','Ili-Balkhash plant','hydropower_plant',NULL)"))
    result=pilot_inventory(engine=db)
    assert [e['entity_id'] for e in result['entities']]==['hpp1']
    assert result['entities'][0]['membership_basis']=='EXPLICIT_SCOPE_BRIDGE'
    assert result['counts']['hydropower_plants']==1
    assert result['counts']['annual_generation_records']==1
    assert result['counts']['distinct_physical_plants'] is None
    assert result['scope']==SCOPE_NAME
    assert result['counts']['satellite_months'] is None
    assert result['satellite_archive']['status']=='unavailable'


def test_missing_bridge_member_requires_curated_and_live_source_proof(db,monkeypatch):
    import backend.analytics.pilot_service as module
    monkeypatch.setattr(module,'_source_memberships',lambda: {'hpp1':[{'source_id':'s1','evidence_id':'f1','source_url':'https://example.test/source'}]})
    with db.begin() as c:
        c.execute(text('CREATE TABLE bridge_hydro_scope_entity(entity_id text,scope_name text)'))
        c.execute(text("INSERT INTO pilot_evidence_source VALUES ('s1','https://example.test/source','2026-11-04','abc',NULL,'Operator','Report','{}')"))
        c.execute(text("INSERT INTO fact_pilot_evidence VALUES ('f1','s1','hpp1','installed_capacity_mw',60,NULL,'MW',NULL,NULL,NULL,'REPORTED_SPECIFICATION','source section','{}')"))
    result=pilot_inventory(engine=db)
    assert result['entities'][0]['membership_basis']=='CURATED_PILOT_SOURCE_MEMBERSHIP'
    assert result['entities'][0]['membership_evidence'][0]['source_id']=='s1'
    with db.begin() as c:
        c.execute(text('DELETE FROM fact_pilot_evidence'))
    assert pilot_inventory(engine=db)['entities']==[]


def test_satellite_inventory_preserves_scope_and_composite_metadata(db,monkeypatch):
    import backend.analytics.pilot_service as module
    from backend.eo.archive_analysis import ILI_ENTITY_ID
    from scripts.ingest_pilot_satellite_archive import SCHEMA
    monkeypatch.setattr(module,'_source_memberships',lambda: {})
    with db.begin() as c:
        c.execute(text('CREATE TABLE bridge_hydro_scope_entity(entity_id text,scope_name text)'))
        for ddl in SCHEMA:
            c.execute(text(ddl))
        c.execute(text('INSERT INTO pilot_satellite_month VALUES (:job,:month,:entity,:component,:scope,:start,:end,:quality,:validation,:metadata)'),{
            'job':'job1','month':'2026-10','entity':ILI_ENTITY_ID,'component':'delta-envelope',
            'scope':'ILI_DELTA','start':'2026-10-01','end':'2026-10-31','quality':'COMPLETE',
            'validation':'COMPUTED_UNVALIDATED','metadata':json.dumps({'archive_path':'C:/private/archive','published_month':{'water_area_km2':3.2,'mask_tiles':[{'path':'C:/private/mask.tif','sha256':'abc'}]},'spatial_semantics':'REQUESTED_AOI_NOT_ENTIRE_WATER_BODY'})})
        c.execute(text("INSERT INTO pilot_satellite_scene VALUES ('s1','provider','2026-10-03','{}','https://example.test/scene')"))
        c.execute(text("INSERT INTO bridge_pilot_satellite_scene VALUES ('job1','2026-10','s1',false)"))
    result=pilot_inventory(engine=db)
    assert result['counts']['satellite_months']==1
    assert result['counts']['satellite_catalogue_scenes']==1
    assert result['counts']['satellite_used_scene_associations']==0
    record=result['satellite_archive']['months'][0]
    assert record['metadata']['published_month']['water_area_km2']==3.2
    assert record['object_scope']=='ILI_DELTA'
    assert record['scientific_validation']=='COMPUTED_UNVALIDATED'
    assert 'archive_path' not in record['metadata']
    assert record['metadata']['published_month']['mask_tiles']==[{'sha256':'abc'}]


def test_kazakhstan_fallback_excludes_chinese_source_memberships(tmp_path):
    from backend.analytics.pilot_service import _read_memberships
    path=tmp_path/'manifest.json'
    payload={'schema_version':'ili-balkhash-hpp-evidence/v1','sources':[{'source_id':'s1','url':'https://example.org/source'}],
        'facts':[{'entity_id':country,'evidence_id':'e-'+country,'source_id':'s1','source_locator':'paragraph',
                  'metadata':{'country_code':country}} for country in ['CN','KZ']]}
    payload['facts'].append({'entity_id':'legacy','evidence_id':'e-legacy','source_id':'s1','source_locator':'paragraph'})
    path.write_text(json.dumps(payload),encoding='utf-8')
    stat=path.stat()
    assert set(_read_memberships(str(path),stat.st_mtime_ns,stat.st_size))=={'KZ','legacy'}
