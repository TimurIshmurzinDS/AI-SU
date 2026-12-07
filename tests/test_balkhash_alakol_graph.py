import copy
import hashlib,json
import pytest
from rdflib import URIRef
from scripts.publish_balkhash_alakol_graph import project, BASE, reference_iri, entity_iri, verify_additive, verify_sources


def payload():
    data={'scope_id':'balkhash-alakol-kz-v1','boundary_sha256':'a'*64,'sources':[],
        'members':[{'entity_id':'ent_gauge','membership_basis':'OFFICIAL_MANAGEMENT_BASIN','metadata':{'entity_type':'hydrological_station'},'evidence':{}}],
        'references':[{'reference_feature_id':'HydroRIVERS:1','source_name':'HydroRIVERS','source_feature_id':'1','feature_type':'river_reach','source_sha256':'b'*64,'geometry':{'type':'LineString','coordinates':[[1,1],[2,2]]}},
            {'reference_feature_id':'HydroRIVERS:2','source_name':'HydroRIVERS','source_feature_id':'2','feature_type':'river_reach','source_sha256':'b'*64,'geometry':{'type':'LineString','coordinates':[[2,2],[3,3]]}}],
        'edges':[{'subject_id':'HydroRIVERS:1','object_id':'HydroRIVERS:2','predicate':'SOURCE_NEXT_DOWN','edge_sha256':'c'*64,
            'evidence_json':{'source_sha256':'b'*64,'source_url':'https://data.hydrosheds.org/source.zip','source_field':'NEXT_DOWN','source_value':2,'causal_inference_allowed':False}}],
        'identity_conflicts':[{'entity_id':'unknown','resolution':'UNRESOLVED'}], 'limitations':[]}
    for r in data['references']: r.update(scope_id=data['scope_id'],boundary_sha256=data['boundary_sha256'])
    for r in data['members']: r['evidence']['boundary_sha256']=data['boundary_sha256']
    for r in data['edges']:
        r['scope_id']=data['scope_id']; r['evidence_json']['boundary_sha256']=data['boundary_sha256']
        r['edge_sha256']=hashlib.sha256(json.dumps({k:v for k,v in r.items() if k!='edge_sha256'},sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
    return data



def test_routing_is_source_qualified_not_observed_or_engineering():
    graph,gate=project(payload())
    assert (reference_iri('HydroRIVERS:1'),URIRef(BASE+'sourceNextDown'),reference_iri('HydroRIVERS:2'))in graph
    assert not list(graph.triples((None,URIRef(BASE+'feeds'),None)))
    assert not list(graph.triples((entity_iri('ent_gauge'),URIRef(BASE+'monitors'),None)))
    assert gate['hydropower_potential_calculated']is False and gate['complete_supported_chains']==0
    assert gate['unresolved_identity_count']==1


def test_unknown_or_proximity_edge_cannot_enter_confirmed_graph():
    data=payload();data['edges'][0]['predicate']='NEAREST_REACH'
    with pytest.raises(ValueError,match='Unsupported'):project(data)
    data=payload();data['edges'][0]['object_id']='HydroRIVERS:999'
    with pytest.raises(ValueError,match='endpoint'):project(data)
    data=payload();data['edges'][0]['evidence_json']['causal_inference_allowed']=True
    with pytest.raises(ValueError,match='causal'):project(data)


def test_verification_requires_all_expected_and_preserves_prior():
    expected,_=project(payload());before=set();actual=set(expected)
    assert verify_additive(expected,before,actual)['missing_required_triples']==0
    with pytest.raises(ValueError,match='missing'):verify_additive(expected,before,set())
    prior=(URIRef('urn:prior'),URIRef('urn:predicate'),URIRef('urn:value'))
    with pytest.raises(ValueError,match='preserv'):verify_additive(expected,{prior},actual)


def test_scope_boundary_and_assertion_identity_are_bound():
    for field in ('scope_id','boundary_sha256'):
        data=payload();data['references'][0][field]='wrong'
        with pytest.raises(ValueError,match='scope|boundary'):project(data)
    data=payload();data['edges'][0]['edge_sha256']='0'*64
    with pytest.raises(ValueError,match='assertion'):project(data)

def test_historical_source_requires_identical_archived_bytes(tmp_path):
    current=tmp_path/'current';current.write_bytes(b'new')
    snapshot=tmp_path/'snapshot';snapshot.write_bytes(b'original')
    sources=[{'path':'current','sha256':hashlib.sha256(b'original').hexdigest()}]
    with pytest.raises(ValueError,match='Changed'):verify_sources(sources,tmp_path,[])
    result=verify_sources(sources,tmp_path,[snapshot])
    assert result[0]['original_path']=='current' and result[0]['snapshot_path']=='snapshot'
    snapshot.write_bytes(b'wrong')
    with pytest.raises(ValueError,match='Changed'):verify_sources(sources,tmp_path,[snapshot])
