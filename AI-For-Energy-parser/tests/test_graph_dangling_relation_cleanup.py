from src.canonical.entity_registry import EntityRegistry
from src.canonical.models import CanonicalEntity
from src.canonical.relations import CanonicalAssertion, CanonicalRelation
from src.graph.projector import GraphProjector
from src.semantics.store import SemanticStore


def test_graph_projection_skips_dangling_relation_and_its_assertion(tmp_path):
    registry = EntityRegistry(tmp_path / "entities.jsonl")
    entity = CanonicalEntity(
        entity_id="ent_present",
        entity_type="river",
        canonical_name="Ile River",
        normalized_name="ile river",
    )
    registry.entities[entity.entity_id] = entity
    registry._rebuild_lookup()

    store = SemanticStore(tmp_path / "semantic")
    store.save(
        relations=[
            CanonicalRelation(
                relation_id="rel_dangling",
                subject_entity_id="ent_present",
                predicate="FLOWS_INTO",
                object_entity_id="ent_missing",
            )
        ],
        assertions=[
            CanonicalAssertion(
                assertion_id="assert_dangling",
                relation_id="rel_dangling",
                asset_id="asset_1",
                source_name="test",
                extraction_method="test",
            )
        ],
    )

    result = GraphProjector(
        entity_registry=registry,
        semantic_store=store,
        output_root=tmp_path / "graph",
    ).build()

    assert result.relations == 0
    assert result.assertions == 0


def test_graph_projection_excludes_out_of_scope_relation_provenance(tmp_path):
    registry = EntityRegistry(tmp_path / "entities.jsonl")
    visible = CanonicalEntity(
        entity_id="ent_visible", entity_type="river", canonical_name="Ile River",
        normalized_name="ile river", metadata={"scope": "ili-balkhash"},
    )
    hidden = CanonicalEntity(
        entity_id="ent_hidden", entity_type="river", canonical_name="Outside River",
        normalized_name="outside river", metadata={"human_graph_hidden": True, "scope_status": "OUT_OF_SCOPE"},
    )
    registry.entities = {visible.entity_id: visible, hidden.entity_id: hidden}
    registry._rebuild_lookup()
    store = SemanticStore(tmp_path / "semantic")
    store.save(
        relations=[CanonicalRelation(
            relation_id="rel_hidden", subject_entity_id="ent_visible",
            predicate="FLOWS_INTO", object_entity_id="ent_hidden",
        )],
        assertions=[CanonicalAssertion(
            assertion_id="assert_hidden", relation_id="rel_hidden",
            asset_id="asset_1", source_name="test", extraction_method="test",
        )],
    )

    result = GraphProjector(
        entity_registry=registry, semantic_store=store, output_root=tmp_path / "graph",
    ).build()

    assert result.relations == 0
    assert result.assertions == 0
    assert result.provenance_triples == 0
