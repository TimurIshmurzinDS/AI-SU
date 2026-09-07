import json

from src.web_pipeline.global_entities import (
    GlobalEntityRegistryBridge,
)


def test_new_web_entity_persists_region(tmp_path):
    path = tmp_path / "entities.jsonl"
    registry = GlobalEntityRegistryBridge(path=path)

    result = registry.apply_resolution(
        entity_type="hydropower_plant",
        name="Шульбинская ГЭС",
        source_name="kegoc",
        source_url="https://example.test",
        region="Kazakhstan",
    )

    assert result.region == "Kazakhstan"

    row = json.loads(
        path.read_text(encoding="utf-8").strip()
    )
    assert row["region"] == "Kazakhstan"


def test_reused_web_entity_is_enriched_with_region(tmp_path):
    path = tmp_path / "entities.jsonl"
    path.write_text(
        json.dumps(
            {
                "entity_id": "hpp-1",
                "entity_type": "hydropower_plant",
                "canonical_name": "Бухтарминский ГЭК",
                "aliases": [],
                "metadata": {},
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    registry = GlobalEntityRegistryBridge(path=path)

    result = registry.apply_resolution(
        entity_type="hydropower_plant",
        name="Бухтарминский ГЭК",
        source_name="kegoc",
        source_url="https://example.test",
        region="Kazakhstan",
    )

    assert result.status == "REUSED"
    assert result.region == "Kazakhstan"

    row = json.loads(
        path.read_text(encoding="utf-8").strip()
    )
    assert row["region"] == "Kazakhstan"
