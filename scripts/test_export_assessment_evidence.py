import hashlib
import json

from scripts.export_assessment_evidence import build_graph, atomic_json


def test_graph_retains_assertion_dependencies_without_causal_edges():
    graph = build_graph([{
        'entity': {'entity_id':'hpp1'},
        'related_entities':[{'entity_id':'river1'}],
        'relations':[
            {'id':'r1','subject_id':'hpp1','object_id':'river1','predicate':'LOCATED_ON','depends_on':[]},
            {'id':'r2','subject_id':'hpp1','object_id':'station1','predicate':'RELATED_SAME_RIVER','depends_on':['r1']},
        ],
        'records':[{'evidence_id':'record1','entity_id':'hpp1','metric':'capacity','provenance':[]}],
        'sources':[],
    }])
    assert graph['causal_inference_allowed'] is False
    assert {'from':'relation:r2','to':'relation:r1','type':'DEPENDS_ON'} in graph['edges']
    assert {'from':'record:record1','to':'entity:hpp1','type':'DESCRIBES_ENTITY'} in graph['edges']
    assert graph['unresolved_node_ids'] == []
    assert len({n['id'] for n in graph['nodes']}) == len(graph['nodes'])


def test_atomic_json_hash_matches_bytes(tmp_path):
    path = tmp_path/'export.json'
    result = atomic_json(path, {'unicode':'ГЭС','missing':None})
    assert json.loads(path.read_text(encoding='utf-8'))['unicode'] == 'ГЭС'
    assert result['sha256'] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert not list(tmp_path.glob('*.tmp'))


def test_graph_retains_superseded_attribution_dependency():
    graph=build_graph([{'entity':{'entity_id':'new'},'relations':[],'sources':[],
        'records':[{'evidence_id':'corrected','entity_id':'new','metric':'generation_annual','provenance':[],
            'attribution_review':{'original_evidence_id':'original','evidence':{}}}],
        'superseded_records':[{'evidence_id':'original','entity_id':'old','metric':'generation_annual','provenance':[]}]}])
    assert {'from':'record:corrected','to':'record:original','type':'CORRECTS_ATTRIBUTION_OF'} in graph['edges']
    assert graph['unresolved_node_ids']==[]
