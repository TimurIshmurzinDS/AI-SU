from types import SimpleNamespace

from src.graph.projector import GraphProjector
from src.graph.iris import entity_iri, relation_iri
from src.graph import vocab


def _project(predicate_name='LOCATED_IN', metadata=None):
    projector = GraphProjector(
        entity_registry=SimpleNamespace(),
        semantic_store=SimpleNamespace(),
    )
    semantic = set()
    provenance = set()
    relation = SimpleNamespace(
        relation_id='rel_test',
        subject_entity_id='ent_a',
        object_entity_id='ent_b',
        status='ACTIVE',
        metadata=metadata or {},
    )
    projector._project_relation(
        semantic,
        provenance,
        relation,
        vocab.PREDICATE_BY_NAME[predicate_name],
    )
    return semantic, provenance


def test_relation_resource_not_in_semantic_graph():
    semantic, provenance = _project()
    rel = relation_iri('rel_test')
    assert all(rel not in t for t in semantic)
    assert any(rel in t for t in provenance)


def test_semantic_graph_keeps_direct_domain_edge():
    semantic, _ = _project()
    subject = entity_iri('ent_a')
    obj = entity_iri('ent_b')
    assert any(
        subject in t and obj in t and 'locatedIn' in t
        for t in semantic
    )


def test_provenance_keeps_relation_structure():
    _, provenance = _project('FEEDS', {'source': 'test'})
    rel = relation_iri('rel_test')
    assert any(rel in t and vocab.RELATION_SUBJECT in t for t in provenance)
    assert any(rel in t and vocab.RELATION_PREDICATE in t for t in provenance)
    assert any(rel in t and vocab.RELATION_OBJECT in t for t in provenance)
    assert any(rel in t and vocab.METADATA_JSON in t for t in provenance)
