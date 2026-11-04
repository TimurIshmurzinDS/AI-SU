import json

import pytest
from sqlalchemy import create_engine, text

from backend.analytics.assessment_evidence import entity_evidence, assessment_inventory


@pytest.fixture
def db():
    engine = create_engine('sqlite://')
    schemas = {
        'dim_entity': 'entity_id text,canonical_name text,entity_type text,region_id text',
        'dim_energy_facility': 'entity_id text,capacity_mw real,metadata json',
        'vw_hydropower_generation_normalized': 'station_entity_id text,year int,quarter int,source_name text,generation_normalization_factor real,generation_value_normalized real,generation_normalization_status text,generation_normalization_confidence text,generation_reference_unit text',
        'bridge_energy_relation': 'relation_id text,subject_entity_id text,predicate text,object_entity_id text,relation_status text,metadata json',
        'bridge_hpp_hydrology_station': 'link_id text,hpp_entity_id text,station_entity_id text,river_entity_id text,station_role text,derivation_method text,evidence json',
        'fact_hydropower_generation_annual': 'station_entity_id text,year int,generation_value real,generation_unit text,source_name text,source_asset_id text,source_table_id text,source_row int,metadata json',
        'fact_hydropower_generation_quarterly': 'station_entity_id text,year int,quarter int,generation_value real,generation_unit text,unit_status text,source_name text,source_sheet text,source_row int,metadata json',
        'fact_hydropower_tariff': 'station_entity_id text,tariff_value real,tariff_unit text,unit_status text,source_name text,source_sheet text,source_row int,metadata json',
        'fact_hydropower_workforce': 'station_entity_id text,female_jobs int,male_jobs int,total_jobs int,total_jobs_derivation text,source_name text,source_sheet text,source_row int,metadata json',
        'fact_observation': 'canonical_fact_id text,entity_id text,parameter_id text,value_numeric real,unit text,observation_date date,canonical_metadata json',
        'dim_parameter': 'parameter_id text,parameter_name text',
        'fact_provenance': 'canonical_fact_id text,asset_id text,source_id text,evidence_id text,metadata json',
        'dim_document': 'asset_id text,source_id text,original_filename text,source_url text,publication_date date,sha256 text',
        'pilot_evidence_source':'source_id text,url text,retrieved_at text,sha256 text,local_path text,publisher text,document_title text,metadata_json json',
        'fact_pilot_evidence':'evidence_id text,source_id text,entity_id text,metric text,value_numeric real,value_text text,unit text,period_start text,period_end text,reporting_year int,temporal_basis text,source_locator text,metadata_json json',
    }
    with engine.begin() as c:
        for table, columns in schemas.items():
            c.execute(text(f'CREATE TABLE {table} ({columns})'))
        c.execute(text("INSERT INTO dim_entity VALUES ('hpp1','Plant','hydropower_plant',NULL),('river1','River','river',NULL),('station1','Gauge','hydrological_station',NULL)"))
        c.execute(text("INSERT INTO fact_hydropower_generation_annual VALUES ('hpp1',2024,12,'million_kWh','KEGOC','asset1','table1',7,'{}')"))
        c.execute(text("INSERT INTO fact_hydropower_generation_quarterly VALUES ('hpp1',2024,1,3,NULL,'UNSPECIFIED_IN_SOURCE','registry','sheet',2,'{}')"))
        c.execute(text("INSERT INTO fact_hydropower_workforce VALUES ('hpp1',2,3,5,'DERIVED_SUM_OF_GENDER_COUNTS','registry','sheet',2,'{}')"))
        c.execute(text("INSERT INTO fact_hydropower_tariff VALUES ('hpp1',0,NULL,'UNSPECIFIED_IN_SOURCE','registry','sheet',2,'{}')"))
        c.execute(text("INSERT INTO dim_document VALUES ('asset1','source1','report.pdf','https://example.test/report',NULL,'abc')"))
        c.execute(text("INSERT INTO bridge_energy_relation VALUES ('r1','hpp1','LOCATED_ON','river1','ACTIVE','{}'),('r2','station1','LOCATED_ON','river1','ACTIVE','{}')"))
        evidence = json.dumps({'hpp_river_relation': {'relation_id':'r1'},'station_river_relation': {'relation_id':'r2'}})
        c.execute(text("INSERT INTO bridge_hpp_hydrology_station VALUES ('link1','hpp1','station1','river1','RELATED_SAME_RIVER','SHARED_SOURCE_BACKED_CANONICAL_RIVER',:e)"), {'e':evidence})
    yield engine
    engine.dispose()


def test_real_identity_links_units_and_undated_workforce(db):
    result = entity_evidence('hpp1', engine=db)
    assert result['status'] == 'ok'
    assert result['causal_inference_allowed'] is False
    records = {r['metric']: r for r in result['records']}
    assert records['generation_annual']['unit'] == 'million_kWh'
    assert records['generation_quarterly']['unit'] is None
    assert records['tariff']['value'] == 0
    assert records['workplaces_total']['period']['resolution'] == 'unknown'
    assert records['workplaces_total']['period']['start'] is None
    assert 'UNVERIFIED_EMPLOYEE_HEADCOUNT' in records['workplaces_total']['limitations']
    assert result['sources'][0]['asset_id'] == 'asset1'
    link = next(r for r in result['relations'] if r['id'] == 'link1')
    assert link['predicate'] == 'RELATED_SAME_RIVER'
    assert link['depends_on'] == ['r1', 'r2']
    assert set(link['depends_on']) <= {r['id'] for r in result['relations']}
    assert records['generation_annual']['provenance'][0]['source_row'] == 7


def test_unknown_identity_and_sql_text_never_resolve(db):
    assert entity_evidence("hpp1' OR 1=1 --", engine=db)['status'] == 'not_found'
    assert entity_evidence('missing', engine=db)['records'] == []


def test_missing_source_is_partial_not_empty_success(db):
    with db.begin() as c:
        c.execute(text('DROP TABLE fact_hydropower_workforce'))
    result = entity_evidence('hpp1', engine=db)
    assert result['status'] == 'partial'
    assert 'workforce' in result['coverage']['unavailable_sections']
    assert result['records']


def test_inventory_uses_ids_and_actual_counts(db):
    result = assessment_inventory(engine=db)
    assert result['entities'][0]['entity_id'] == 'hpp1'
    assert result['counts']['hydropower_plants'] == 1
    assert result['counts']['annual_generation_records'] == 1
    assert result['counts']['workforce_records'] == 1


def test_observations_preserve_fact_provenance(db):
    with db.begin() as c:
        c.execute(text("INSERT INTO dim_parameter VALUES ('q','discharge')"))
        c.execute(text("INSERT INTO fact_observation VALUES ('f1','station1','q',4,'m3/s','2024-01-02','{}')"))
        c.execute(text("INSERT INTO fact_provenance VALUES ('f1','asset1','source1','ev1','{}')"))
    result = entity_evidence('station1', engine=db)
    obs = next(r for r in result['records'] if r['metric']=='discharge')
    assert obs['evidence_id'] == 'f1'
    assert obs['provenance'][0]['asset_id'] == 'asset1'
    assert obs['period']['start'] == '2024-01-02'


def test_missing_asset_document_is_visible_gap(db):
    with db.begin() as c:
        c.execute(text('DELETE FROM dim_document'))
    result = entity_evidence('hpp1', engine=db)
    assert result['status'] == 'partial'
    gap = next(g for g in result['gaps'] if g['code']=='UNRESOLVED_SOURCE_ASSETS')
    assert gap['ids'] == ['asset1']


def test_bounded_records_report_truncation(db):
    with db.begin() as c:
        c.execute(text("INSERT INTO dim_parameter VALUES ('q','discharge')"))
        for i in range(205):
            c.execute(text("INSERT INTO fact_observation VALUES (:id,'station1','q',4,'m3/s','2024-01-02','{}')"), {'id':f'f{i:04}'})
    result = entity_evidence('station1', engine=db)
    assert len(result['records']) == 200
    assert 'observations' in result['coverage']['truncated']
    assert result['status'] == 'partial'


def test_readiness_and_assertion_status_are_explicit(db):
    result = entity_evidence('hpp1', engine=db)
    codes = {g['code'] for g in result['gaps']}
    assert {'MISSING_NET_HEAD','MISSING_TURBINE_FLOW','MISSING_EFFICIENCY'} <= codes
    records = {r['metric']:r for r in result['records']}
    assert records['generation_annual']['calculation_gate']['unit_qualified'] is True
    assert records['generation_quarterly']['calculation_gate']['unit_qualified'] is False
    assert records['tariff']['calculation_gate']['period_qualified'] is False
    assert next(r for r in result['relations'] if r['id']=='r1')['verification_status'] == 'ASSERTED_NOT_INDEPENDENTLY_VERIFIED'
    assert records['generation_annual']['evidence_id'] == 'fact_hydropower_generation_annual:hpp1:2024:KEGOC'


def test_safe_fixed_root_asset_metadata_fallback(db, tmp_path, monkeypatch):
    import backend.analytics.assessment_evidence as module
    monkeypatch.setattr(module, 'EVIDENCE_ROOT', tmp_path)
    asset = 'asset_' + 'a'*32
    directory = tmp_path / asset
    directory.mkdir()
    (directory/'evidence.jsonl').write_text(json.dumps({'asset_id':asset,'kind':'metadata','content':{
        'asset_id':asset,'source_url':'https://example.test/source.pdf','sha256':'verified-hash',
        'original_filename':'source.pdf'}})+'\n', encoding='utf-8')
    with db.begin() as c:
        c.execute(text('UPDATE fact_hydropower_generation_annual SET source_asset_id=:id'), {'id':asset})
    result = entity_evidence('hpp1', engine=db)
    assert result['sources'][0]['source_url'] == 'https://example.test/source.pdf'
    assert result['sources'][0]['metadata_origin'] == 'extracted_asset_metadata'
    assert result['status'] == 'ok'
    assert module._asset_metadata('../escape') is None


def test_capacity_and_energy_have_separate_normalized_dimensions(db):
    with db.begin() as c:
        c.execute(text("INSERT INTO dim_energy_facility VALUES ('hpp1',60,:metadata)"), {'metadata':json.dumps({'source_name':'registry','source_sheet':'sheet','source_row':2})})
        c.execute(text("INSERT INTO vw_hydropower_generation_normalized VALUES ('hpp1',2024,1,'registry',0.001,0.003,'INFERRED_SCALE_CORRECTION','HIGH','SOURCE_REFERENCE_SCALE_UNSPECIFIED')"))
    records = {r['metric']:r for r in entity_evidence('hpp1',engine=db)['records']}
    assert records['capacity']['normalized_quantity']['unit'] == 'MW'
    assert records['generation_annual']['normalized_quantity']['value'] == 12000
    assert records['generation_annual']['normalized_quantity']['unit'] == 'MWh'
    assert records['generation_quarterly']['normalized_quantity']['value'] is None
    scale = records['generation_quarterly']['reference_scale_normalization']
    assert scale['interpretation'] == 'NOT_PHYSICAL_UNIT_CONVERSION'
    assert scale['factor'] == 0.001
    assert records['capacity']['provenance'][0]['source_row'] == 2


def test_curated_reconciliation_preserves_raw_and_blocks_conflicted_annual(db, tmp_path, monkeypatch):
    import backend.analytics.assessment_evidence as module
    path = tmp_path/'units.json'
    path.write_text(json.dumps({'schema_version':'quarterly-unit-interpretation-v1',
        'quarterly_records':[{'evidence_id':'fact_hydropower_generation_quarterly:hpp1:2024:1:registry',
            'expected_value':3,'source_row':2,'source_sheet':'sheet',
            'status':'CORROBORATED_ANNUAL_ROUNDING_NOT_SOURCE_DECLARED','candidate_unit':'million_kWh','candidate_mwh':3000}],
        'annual_attribution_conflicts':[{'evidence_id':'fact_hydropower_generation_annual:hpp1:2024:KEGOC',
            'expected_value':12,'source_row':7,'source_asset_id':'asset1','status':'ENTITY_ATTRIBUTION_CONFLICT',
            'proposed_entity_id':'another-plant'}], 'source_record_crosswalk':[]}),encoding='utf-8')
    monkeypatch.setattr(module,'INTERPRETATION_PATH',path)
    result = entity_evidence('hpp1',engine=db)
    records = {r['metric']:r for r in result['records']}
    annual = records['generation_annual']
    assert annual['value']==12 and annual['entity_id']=='hpp1'
    assert annual['normalized_quantity']['value']==12000
    assert annual['calculation_gate']['interpretation_eligible'] is False
    assert 'ENTITY_ATTRIBUTION_CONFLICT' in annual['limitations']
    quarterly = records['generation_quarterly']
    assert quarterly['unit'] is None
    assert quarterly['normalized_quantity']['value'] is None
    assert quarterly['unit_reconciliation']['candidate_mwh']==3000
    assert result['status']=='partial'


def test_source_record_alias_does_not_merge_physical_identity(db,tmp_path,monkeypatch):
    import backend.analytics.assessment_evidence as module
    path=tmp_path/'units.json'
    path.write_text(json.dumps({'schema_version':'quarterly-unit-interpretation-v1','quarterly_records':[],
        'annual_attribution_conflicts':[],'source_record_crosswalk':[
            {'alias_entity_id':'hpp-alias','canonical_entity_id':'hpp1',
             'classification':'CONFIRMED_SAME_SOURCE_RECORD','equivalence_type':'SAME_SOURCE_REGISTRY_RECORD',
             'evidence':{'capacity_consistent':True,'bin_verified_against_original':True,'source_row':2,
                         'source_sheet':'sheet','source_name':'registry','original_workbook_sha256':'abc'}}]}),encoding='utf-8')
    monkeypatch.setattr(module,'INTERPRETATION_PATH',path)
    result=entity_evidence('hpp1',engine=db)
    alias=next(r for r in result['relations'] if r['predicate']=='SAME_SOURCE_REGISTRY_RECORD')
    assert alias['physical_entity_equivalence_asserted'] is False
    assert alias['subject_id']=='hpp-alias' and alias['object_id']=='hpp1'
    assert result['entity']['entity_id']=='hpp1'


def test_reconciliation_stale_value_is_not_reused(db,tmp_path,monkeypatch):
    import backend.analytics.assessment_evidence as module
    path=tmp_path/'units.json'
    path.write_text(json.dumps({'schema_version':'quarterly-unit-interpretation-v1','quarterly_records':[
        {'evidence_id':'fact_hydropower_generation_quarterly:hpp1:2024:1:registry','expected_value':999,
         'source_row':2,'source_sheet':'sheet','candidate_mwh':999000}],
         'annual_attribution_conflicts':[],'source_record_crosswalk':[]}),encoding='utf-8')
    monkeypatch.setattr(module,'INTERPRETATION_PATH',path)
    result=entity_evidence('hpp1',engine=db)
    record=next(r for r in result['records'] if r['metric']=='generation_quarterly')
    assert record['unit_reconciliation']['status']=='INTERPRETATION_SNAPSHOT_MISMATCH'
    assert 'candidate_mwh' not in record['unit_reconciliation']


def test_pilot_source_chain_and_design_values_do_not_unlock_operations(db):
    with db.begin() as c:
        c.execute(text("INSERT INTO pilot_evidence_source VALUES ('pilot-source','https://example.test/design','2026-11-04','abc','private/local/path','Operator','Plant design','{}')"))
        c.execute(text("INSERT INTO fact_pilot_evidence VALUES ('pilot-head','pilot-source','hpp1','design_head',50,NULL,'m',NULL,NULL,NULL,'DESIGN_PARAMETER','page 2','{}')"))
        c.execute(text("INSERT INTO fact_pilot_evidence VALUES ('pilot-capacity','pilot-source','hpp1','installed_capacity',60000,NULL,'kW',NULL,NULL,NULL,'DESIGN_PARAMETER','page 3','{}')"))
    result=entity_evidence('hpp1',engine=db)
    record=next(r for r in result['records'] if r['evidence_id']=='pilot-capacity')
    assert record['normalized_quantity']['value']==60
    assert record['normalized_quantity']['unit']=='MW'
    assert record['temporal_basis']=='DESIGN_PARAMETER'
    source=next(s for s in result['sources'] if s['asset_id']=='pilot-source')
    assert source['source_url']=='https://example.test/design'
    assert 'local_path' not in source
    assert {'MISSING_NET_HEAD','MISSING_TURBINE_FLOW'} <= {g['code'] for g in result['gaps']}
    assert assessment_inventory(engine=db)['counts']['pilot_evidence_records']==2


def test_optional_pilot_tables_unavailable_are_explicit_without_breaking_baseline(db):
    with db.begin() as c:
        c.execute(text('DROP TABLE fact_pilot_evidence'))
    result=entity_evidence('hpp1',engine=db)
    assert result['status']=='ok'
    assert 'pilot_records' in result['coverage']['optional_unavailable_sections']
    assert assessment_inventory(engine=db)['counts']['pilot_evidence_records'] is None


def test_pilot_annual_observation_satisfies_presence_but_design_energy_does_not(db):
    with db.begin() as c:
        c.execute(text('DELETE FROM fact_hydropower_generation_annual'))
        c.execute(text("INSERT INTO pilot_evidence_source VALUES ('p','https://example.test/report','2026-11-04','abc',NULL,'Operator','Report','{}')"))
        c.execute(text("INSERT INTO fact_pilot_evidence VALUES ('energy','p','hpp1','generation_annual_mwh',1000,NULL,'MWh','2024-01-01','2024-12-31',2024,'OBSERVED_REPORT','annual table','{}')"))
    result=entity_evidence('hpp1',engine=db)
    assert 'NO_GENERATION_ANNUAL_RECORDS' not in {g['code'] for g in result['gaps']}
    with db.begin() as c:
        c.execute(text("UPDATE fact_pilot_evidence SET metric='design_mean_annual_energy_mwh',temporal_basis='DESIGN_PARAMETER'"))
    assert 'NO_GENERATION_ANNUAL_RECORDS' in {g['code'] for g in entity_evidence('hpp1',engine=db)['gaps']}


def test_reviewed_attribution_moves_interpretation_not_original_fact(db):
    with db.begin() as c:
        c.execute(text("INSERT INTO dim_entity VALUES ('hpp2','Second','hydropower_plant',NULL)"))
        c.execute(text("INSERT INTO fact_hydropower_generation_annual VALUES ('hpp2',2024,20,'million_kWh','KEGOC','asset1','table1',8,'{}')"))
        c.execute(text("""CREATE VIEW vw_reviewed_hydropower_generation_annual AS
            SELECT CASE WHEN station_entity_id='hpp1' THEN 'hpp2' ELSE 'hpp1' END AS station_entity_id,
            station_entity_id AS original_entity_id,year,generation_value,generation_unit,source_name,
            source_asset_id,source_table_id,source_row,metadata,'correction-'||station_entity_id AS correction_id,
            '{}' AS attribution_evidence FROM fact_hydropower_generation_annual"""))
    result=entity_evidence('hpp1',engine=db)
    annual=[r for r in result['records'] if r['metric']=='generation_annual']
    assert len(annual)==1 and annual[0]['value']==20
    assert annual[0]['entity_id']=='hpp1'
    assert annual[0]['attribution_review']['original_entity_id']=='hpp2'
    assert annual[0]['calculation_gate']['interpretation_eligible'] is True
    assert result['superseded_records'][0]['value']==12
    assert result['superseded_records'][0]['attribution_review']['corrected_entity_id']=='hpp2'
    with db.connect() as c:
        assert c.execute(text("SELECT generation_value FROM fact_hydropower_generation_annual WHERE station_entity_id='hpp1'")).scalar()==12

def test_satellite_month_only_used_scene_derivation_and_no_paths(db):
    from scripts.ingest_pilot_satellite_archive import SCHEMA
    with db.begin() as c:
        for sql in SCHEMA: c.execute(text(sql))
        metadata={'archive_path':'C:/private','result_sha256':'result-hash',
            'published_month':{'water_area_km2':12.5,'quality_flags':['CLOUD_LIMITED'],
            'sources':[{'scene_id':'used','metadata_sha256':'scene-hash','selected_pixels':5}]}}
        c.execute(text("INSERT INTO pilot_satellite_month VALUES ('job','2026-10','river1','delta','ILI_DELTA','2026-10-01','2026-10-31','COMPLETE','COMPUTED_UNVALIDATED',:m)"),{'m':json.dumps(metadata)})
        for scene,used in [('used',True),('unused',False)]:
            c.execute(text("INSERT INTO pilot_satellite_scene VALUES (:s,'Sentinel-2','2026-10-04','{}','https://example.test/scene')"),{'s':scene})
            c.execute(text("INSERT INTO bridge_pilot_satellite_scene VALUES ('job','2026-10',:s,:u)"),{'s':scene,'u':used})
    result=entity_evidence('river1',engine=db)
    record=next(r for r in result['records'] if r['metric']=='satellite_water_area')
    assert record['value']==12.5 and record['unit']=='km2'
    assert record['metadata']['object_scope']=='ILI_DELTA'
    assert record['calculation_gate']['interpretation_eligible'] is False
    edges=[r for r in result['relations'] if r['predicate']=='DERIVED_FROM']
    assert len(edges)==1 and edges[0]['object_id']=='satellite-scene:used'
    assert 'C:/private' not in json.dumps(result)
    assert not any(s['asset_id']=='satellite-scene:unused' for s in result['sources'])
    assert not any(r['metric']=='satellite_water_area' for r in entity_evidence('hpp1',engine=db)['records'])
