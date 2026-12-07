from shapely.geometry import Point, LineString
from backend.analytics.object_relations import spatial_neighbors, project_relations


def test_spatial_neighbors_metric_and_not_flow():
    rows=[{'id':'near','label':'Named river','category':'river','geometry':LineString([(76,43),(76,43.02)]),'source_url':'https://example.org'},
          {'id':'far','label':'Far','category':'station','geometry':Point(77,43)}]
    result=spatial_neighbors('subject',Point(76.001,43.01),rows,1500,20)
    assert len(result['items'])==1
    assert 70<result['items'][0]['distance_m']<100
    assert result['items'][0]['evidence_type']=='GEOMETRIC_ONLY'
    assert result['items'][0]['causal_inference_allowed'] is False


def test_confirmed_relations_require_exact_membership_and_proof():
    entities={'hpp':{'canonical_name':'Plant'},'river':{'canonical_name':'River'}}
    links=[{'link_id':'proof','hpp_entity_id':'hpp','water_entity_id':'river','relation_type':'LOCATED_ON_RIVER',
            'source_url':'https://example.org','source_sha256':'a'*64,'source_id':'src','source_locator':'p1'}]
    assert len(project_relations({'river'},links,[],entities,{},{}))==1
    assert project_relations({'same-name-other-id'},links,[],entities,{}, {})==[]
    assert project_relations({'river'},[{**links[0],'source_url':None}],[],entities,{}, {})==[]


def test_spatial_self_and_empty_name_excluded_and_limit_explicit():
    rows=[{'id':str(i),'label':'River','category':'river','geometry':Point(76,43)} for i in range(3)]
    rows += [{'id':'blank','label':'','category':'lake','geometry':Point(76,43)}]
    result=spatial_neighbors('0',Point(76,43),rows,1500,1)
    assert len(result['items'])==1 and result['truncated']
    assert result['items'][0]['relation_type']=='SPATIAL_INTERSECTION'


def test_same_river_requires_both_source_backed_relations_and_never_claims_inflow():
    entities={k:{'canonical_name':k} for k in ('hpp','station','river')}
    evidence={key:{'relation_id':key,'metadata':{'source_backed':True,'source_name':'registry'}}
              for key in ('hpp_river_relation','station_river_relation')}
    row={'link_id':'bridge','hpp_entity_id':'hpp','station_entity_id':'station','river_entity_id':'river',
         'station_role':'RELATED_SAME_RIVER','derivation_method':'SHARED_SOURCE_BACKED_CANONICAL_RIVER','evidence':evidence}
    sources={'registry':{'base_url':'https://example.org/source'}}
    result=project_relations({'river'},[],[row],entities,sources,{'station':[{'parameter_name':'discharge','unit':'m3/s','numeric_count':0}]})
    assert len(result)==1
    assert result[0]['quantitative_flow_inference_allowed'] is False
    assert result[0]['station_role']=='RELATED_SAME_RIVER'
    assert result[0]['observations'][0]['numeric_count']==0
    local=project_relations({'river'},[],[row],entities,{}, {})
    assert local[0]['provenance']['source_url'] is None
    assert local[0]['provenance']['evidence_chain'][0]['source_access']=='LOCAL_SOURCE_NO_PUBLISHED_URL'
    assert project_relations({'river'},[],[row],entities,sources,{},active_relations={})==[]
    evidence['hpp_river_relation']['metadata']={'source_name':'registry','source_field':'River',
        'semantic_origin':'source_tabular_explicit'}
    assert len(project_relations({'river'},[],[row],entities,sources,{}))==1
    evidence['station_river_relation']['metadata']['source_backed']=False
    assert project_relations({'river'},[],[row],entities,sources,{})==[]


def test_changed_current_active_source_proof_cannot_be_overridden_by_bridge_snapshot():
    entities={k:{'canonical_name':k} for k in ('hpp','station','river')}
    proof={'source_name':'registry','source_backed':True}
    evidence={k:{'relation_id':k,'metadata':dict(proof)} for k in ('hpp_river_relation','station_river_relation')}
    row={'link_id':'bridge','hpp_entity_id':'hpp','station_entity_id':'station','river_entity_id':'river',
         'station_role':'RELATED_SAME_RIVER','derivation_method':'SHARED_SOURCE_BACKED_CANONICAL_RIVER','evidence':evidence}
    active={k:{'subject_entity_id':subject,'predicate':'LOCATED_ON','object_entity_id':'river','metadata':dict(proof)}
            for k,subject in [('hpp_river_relation','hpp'),('station_river_relation','station')]}
    assert len(project_relations({'hpp'},[],[row],entities,{}, {},active))==1
    active['station_river_relation']['metadata']['source_backed']=False
    assert project_relations({'hpp'},[],[row],entities,{}, {},active)==[]
