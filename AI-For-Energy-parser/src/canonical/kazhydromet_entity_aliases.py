from __future__ import annotations

from src.canonical.normalization import normalized_entity_name


_KAZHYDROMET_RESERVOIR_ALIASES = {
    normalized_entity_name("Бұқтырма су қоймасы"): "Бұқтырма су қоймасы",
    normalized_entity_name("Бухтарминское водохранилище"): "Бұқтырма су қоймасы",
    normalized_entity_name("Шүлбі су қоймасы"): "Шүлбі су қоймасы",
    normalized_entity_name("Шульбинское водохранилище"): "Шүлбі су қоймасы",
    normalized_entity_name("Шардара су қоймасы"): "Шардара су қоймасы",
    normalized_entity_name("Шардаринское водохранилище"): "Шардара су қоймасы",
    normalized_entity_name("Қапшағай су қоймасы"): "Қапшағай су қоймасы",
    normalized_entity_name("Капшагайское водохранилище"): "Қапшағай су қоймасы",
}


def kazhydromet_entity_identity(
    *,
    source_name: str | None,
    entity_type: str,
    name: str,
) -> str:
    """
    Resolve only explicit, source-scoped Kazhydromet aliases.

    No fuzzy matching is used. Unknown entities pass through unchanged.
    """
    if str(source_name or "").strip().casefold() != "kazhydromet":
        return name

    if str(entity_type or "").strip().casefold() != "reservoir":
        return name

    key = normalized_entity_name(name)
    return _KAZHYDROMET_RESERVOIR_ALIASES.get(key, name)
