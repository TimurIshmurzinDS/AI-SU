from src.canonical.entity_registry import CanonicalEntity
from src.web_pipeline.global_entities import normalize_exact


def test_web_entity_payload_matches_canonical_schema():
    payload = {
        "entity_id": "test-entity-id",
        "entity_type": "region",
        "canonical_name": "Europe",
        "normalized_name": normalize_exact("Europe"),
        "aliases": [],
        "metadata": {
            "registered_from": "web_pipeline",
        },
    }

    if hasattr(CanonicalEntity, "model_validate"):
        entity = CanonicalEntity.model_validate(payload)
    else:
        entity = CanonicalEntity(**payload)

    assert entity.normalized_name == "europe"
