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
