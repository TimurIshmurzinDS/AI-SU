import json
import pytest
from sqlalchemy import create_engine,text
from backend.analytics.basin_jrc import basin_jrc,append_basin_jrc_evidence
from backend.analytics.assessment_evidence import _Reader
from functools import partial
basin_jrc=partial(basin_jrc,scope_id='ili-balkhash-connected-v1')


@pytest.fixture
def db():
    db=create_engine('sqlite://')
    with db.begin() as c:
        metrics='month text,dataset_version text,grid_area_km2 real,observed_area_km2 real,no_observation_area_km2 real,observed_water_area_km2 real,observed_area_fraction real,metadata_json text'
        c.execute(text('CREATE TABLE reviewed_basin_jrc_month (scope_id text,zone_id text,observed_dry_area_km2 real,'+metrics+')'))
        c.execute(text('CREATE TABLE reviewed_basin_jrc_waterbody (scope_id text,reference_feature_id text,geometry_sha256 text,'+metrics+')'))
        c.execute(text('CREATE TABLE bridge_reviewed_basin_topology (scope_id text,subject_id text,predicate text,object_id text,evidence_json text,edge_sha256 text)'))
        meta=json.dumps({'method':'native','reference_source_sha256':'ref-sha','local_path':'secret',
            'sources':[{'month':'2023-06','source_url':'https://example.test/jrc.tif','sha256':'tile'},
                       {'month':'2023-09','source_url':'https://example.test/other.tif','sha256':'other'}]})
        c.execute(text("INSERT INTO reviewed_basin_jrc_month VALUES ('ili-balkhash-connected-v1','ili-balkhash-full-basin',NULL,'2024-01','1.5',10,0,10,NULL,0,:m)"),{'m':meta})
        c.execute(text("INSERT INTO reviewed_basin_jrc_waterbody VALUES ('ili-balkhash-connected-v1','HydroLAKES:135','geometry','2023-06','1.5',10,8,2,7,.8,:m)"),{'m':meta})
        proof=json.dumps({'source_sha256':'ref-sha','match_method':'STABLE_HYDROLAKES_ID'})
        c.execute(text("INSERT INTO bridge_reviewed_basin_topology VALUES ('ili-balkhash-connected-v1','entity','SOURCE_ID_HAS_REFERENCE_GEOMETRY','HydroLAKES:135',:e,'edge')"),{'e':proof})
    yield db
    db.dispose()


def test_default_full_basin_retains_no_observation_null(db):
    result=basin_jrc(engine=db)
    assert result['count']==1 and result['rows'][0]['observed_water_area_km2'] is None
    assert result['rows'][0]['quality_state']=='NO_OBSERVATIONS'
    assert 'secret' not in json.dumps(result)
    assert basin_jrc(zone_id='4070050230',engine=db)['count']==0
    assert basin_jrc(reference_feature_id='HydroLAKES:135',engine=db)['rows'][0]['sources'][0]['sha256']=='tile'


def test_exact_canonical_bridge_separate_metric_and_month_sources(db):
    result={'records':[],'sources':[]}
    append_basin_jrc_evidence(_Reader(db),result,'entity')
    assert len(result['records'])==1
    record=result['records'][0]
    assert record['metric']=='satellite_water_area_within_reference_polygon' and record['value']==7
    assert record['metadata']['observed_area_fraction']==.8
    assert len(result['sources'])==1 and result['sources'][0]['sha256']=='tile'
    assert record['metadata']['canonical_bridge_sha256']=='edge'
    empty={'records':[],'sources':[]};append_basin_jrc_evidence(_Reader(db),empty,'other')
    assert empty['records']==[]


@pytest.mark.parametrize('kwargs',[{'zone_id':'4070050230','reference_feature_id':'HydroLAKES:135'},
    {'month':'2026-01'},{'zone_id':"4070050230'"},{'limit':101},{'offset':-1},{'reference_feature_id':'file:///private'}])
def test_invalid_selectors(kwargs):
    with pytest.raises(ValueError):basin_jrc(**kwargs)
