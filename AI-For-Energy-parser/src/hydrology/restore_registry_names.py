from __future__ import annotations

from src.canonical.entity_registry import EntityRegistry
from src.canonical.normalization import canonical_display_name, normalized_entity_name
from src.dwh.db import connect


def run() -> dict[str, int]:
    registry = EntityRegistry()
    restored = 0
    for entity in registry.entities.values():
        if entity.entity_type != "hydrological_station" or entity.metadata.get("post_code") is None:
            continue
        reference = next(
            (
                item
                for item in entity.source_refs
                if str(item.source_name or "").casefold().strip() == "hydroposts-ibb"
            ),
            None,
        )
        if reference is None:
            continue
        authoritative_name = canonical_display_name(reference.raw_name)
        if authoritative_name == entity.canonical_name:
            continue
        if entity.canonical_name not in entity.aliases:
            entity.aliases.append(entity.canonical_name)
        entity.canonical_name = authoritative_name
        entity.normalized_name = normalized_entity_name(authoritative_name)
        restored += 1

    registry._rebuild_lookup()
    registry.save()

    updated = 0
    with connect() as conn, conn.cursor() as cur:
        for entity in registry.entities.values():
            if entity.entity_type != "hydrological_station" or entity.metadata.get("post_code") is None:
                continue
            cur.execute(
                """
                UPDATE dim_entity
                SET canonical_name = %s, normalized_name = %s, updated_at = NOW()
                WHERE entity_id = %s
                """,
                (entity.canonical_name, entity.normalized_name, entity.entity_id),
            )
            updated += cur.rowcount
        conn.commit()
    return {"registry_names_restored": restored, "dwh_entities_updated": updated}


if __name__ == "__main__":
    print(run())
