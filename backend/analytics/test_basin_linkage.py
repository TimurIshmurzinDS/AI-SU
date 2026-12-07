import json
import pytest
from sqlalchemy import create_engine,text
from backend.analytics.basin_linkage import basin_linkage
from functools import partial
basin_linkage=partial(basin_linkage,scope_id='ili-balkhash-connected-v1')


def test_graph_stats_exact_incident_edges_and_optional_unavailability():
    db=create_engine('sqlite://')
    with db.begin() as c:
        c.execute(text('CREATE TABLE bridge_reviewed_basin_topology (scope_id text,subject_id text,predicate text,object_id text,evidence_json text,edge_sha256 text)'))
        for s,o,scope in [('a','b','ili-balkhash-connected-v1'),('b','c','ili-balkhash-connected-v1'),('a','z','other')]:
            c.execute(text('INSERT INTO bridge_reviewed_basin_topology VALUES (:scope,:s,\'SOURCE_NEXT_DOWN\',:o,:e,\'hash\')'),
                {'scope':scope,'s':s,'o':o,'e':json.dumps({'source_sha256':'source','local_path':'private'})})
    summary=basin_linkage(engine=db)
    assert summary['edges']==[] and summary['total_edges']==2
    assert summary['optional_tables']['hpp_water']['status']=='unavailable'
    assert summary['optional_tables']['satellite']['status']=='unavailable'
    first=basin_linkage('b',limit=1,engine=db)
    assert first['incident_count']==2 and first['has_more'] and len(first['edges'])==1
    assert 'private' not in json.dumps(first)
    second=basin_linkage('b',limit=1,offset=1,engine=db)
    assert second['edges'][0]['subject_id']=='b' and not second['has_more']
    assert basin_linkage("b' OR 1=1",engine=db)['incident_count']==0
    db.dispose()


@pytest.mark.parametrize('kwargs',[{'limit':101},{'offset':-1},{'node_id':''},{'node_id':'a'*513},{'limit':False}])
def test_invalid_inputs(kwargs):
    with pytest.raises(ValueError):basin_linkage(**kwargs)


def test_documentary_hpp_links_have_separate_paging_and_public_proof():
    db=create_engine('sqlite://')
    with db.begin() as c:
        c.execute(text('CREATE TABLE bridge_reviewed_basin_topology (scope_id text,subject_id text,predicate text,object_id text,evidence_json text,edge_sha256 text)'))
        c.execute(text('''CREATE TABLE reviewed_hpp_water_link (link_id text,hpp_entity_id text,
            water_entity_id text,relation_type text,source_id text,source_url text,source_sha256 text,
            source_locator text,metadata_json text)'''))
        for i in range(7):
            c.execute(text('''INSERT INTO reviewed_hpp_water_link VALUES (:id,'hpp','river',
                'USES_WATER_FROM','src','https://example.test/proof','sha','page2',:meta)'''),
                {'id':f'link{i}','meta':json.dumps({'local_path':'private','arbitrary':'hidden'})})
    result=basin_linkage('hpp',limit=2,engine=db)
    assert result['incident_count']==0 and result['edges']==[]
    assert result['documentary_count']==7 and result['documentary_has_more']
    assert len(result['documentary_edges'])==2
    assert result['documentary_edges'][0]['source_url']=='https://example.test/proof'
    assert not result['documentary_edges'][0]['causal_inference_allowed']
    assert 'private' not in json.dumps(result) and 'arbitrary' not in json.dumps(result)
    assert len(basin_linkage('river',limit=2,offset=6,engine=db)['documentary_edges'])==1
    assert basin_linkage(engine=db)['documentary_edges']==[]
    db.dispose()
