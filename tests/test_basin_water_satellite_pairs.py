import json
from unittest.mock import Mock
import pytest

from sqlalchemy import create_engine, text

from backend.analytics.basin_water_satellite_pairs import water_satellite_pairs


@pytest.mark.parametrize('identifier', ['', 'x'*257, '../private', None])
def test_invalid_identifier_never_opens_database(monkeypatch, identifier):
    factory = Mock(side_effect=AssertionError('must not open'))
    monkeypatch.setattr('backend.analytics.service.engine', factory)
    with pytest.raises(ValueError):
        water_satellite_pairs(identifier)
    factory.assert_not_called()


def test_engine_ownership_on_success_and_failure(monkeypatch):
    db = create_engine('sqlite://')
    dispose = Mock(wraps=db.dispose)
    monkeypatch.setattr(db, 'dispose', dispose)
    monkeypatch.setattr('backend.analytics.service.engine', lambda: db)
    water_satellite_pairs('entity', db)
    dispose.assert_not_called()
    water_satellite_pairs('entity')
    assert dispose.call_count == 1
    monkeypatch.setattr('backend.analytics.basin_water_satellite_pairs._Reader.rows', Mock(side_effect=RuntimeError('failed')))
    with pytest.raises(RuntimeError):
        water_satellite_pairs('entity')
    assert dispose.call_count == 2


def test_missing_optional_tables_and_no_matches():
    result = water_satellite_pairs('entity', create_engine('sqlite://'))
    assert result['pairs'] == []
    assert result['coverage']['unavailable_sections']
    assert result['causal_inference_allowed'] is False


def test_exact_month_entity_scope_and_public_fields():
    db = create_engine('sqlite://')
    with db.begin() as c:
        c.execute(text('CREATE TABLE basin_water_source(source_id TEXT,url TEXT,sha256 TEXT)'))
        c.execute(text("INSERT INTO basin_water_source VALUES ('source','https://example.org/report','hash')"))
        c.execute(text('CREATE TABLE fact_basin_water_resource(evidence_id TEXT,entity_id TEXT,metric TEXT,value_numeric REAL,unit TEXT,period_start TEXT,period_end TEXT,temporal_resolution TEXT,spatial_scope TEXT,source_id TEXT,source_locator TEXT)'))
        for eid,entity,start,end,scope in [('whole','entity','2023-06-01','2023-06-30','WHOLE_WATERBODY'),('section','entity','2023-06-01','2023-06-30','WEST'),('other','other','2023-06-01','2023-06-30','WHOLE_WATERBODY'),('partial','entity','2023-06-02','2023-06-30','WHOLE_WATERBODY')]:
            c.execute(text("INSERT INTO fact_basin_water_resource VALUES (:eid,:entity,'water_level',478.19,'m_Baltic',:start,:end,'MONTHLY_MEAN',:scope,'source','table 2.5')"),locals())
        c.execute(text('CREATE TABLE reviewed_basin_satellite_month(job_id TEXT,month TEXT,canonical_entity_id TEXT,metadata_json TEXT)'))
        meta={'period_start':'2023-06-01','period_end':'2023-06-30','result_sha256':'result',
              'archive_path':'PRIVATE', 'published_month':{'water_area_km2':900,'water_area_lower_km2':890,'water_area_upper_km2':920},
              'selected_sources':[{'scene_id':'used','selected_pixels':2,'source_url':'https://example.org/scene','local_path':'PRIVATE'}, {'scene_id':'catalogue-only','selected_pixels':0}]}
        c.execute(text("INSERT INTO reviewed_basin_satellite_month VALUES ('job','2023-06','entity',:meta)"),{'meta':json.dumps(meta)})
    result = water_satellite_pairs('entity',db)
    assert len(result['pairs']) == 1
    pair = result['pairs'][0]
    assert {r['evidence_id'] for r in pair['water_levels']} == {'whole','section'}
    assert pair['simultaneous_acquisition'] is False
    assert pair['satellite']['water_area_km2'] == 900
    assert [s['scene_id'] for s in pair['satellite']['selected_sources']] == ['used']
    assert 'PRIVATE' not in json.dumps(result)
    assert water_satellite_pairs('unrelated',db)['pairs'] == []
