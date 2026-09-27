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
    normalized_entity_name("Капшагайское (Алматин. обл.)"): "Қапшағай су қоймасы",
    normalized_entity_name("Бартогайское (Алматин. обл.)"): "Bartogay Reservoir",
}

# Reviewed exact labels from Kazhydromet 2024+ hydrology tables.  The target
# names are the authoritative HydroPosts IBB registry identities (post codes
# are recorded in the station closure audit).  These are deliberately
# source-scoped exact mappings: no fuzzy spelling or nearest-station inference
# is performed.
_KAZHYDROMET_STATION_ALIASES = {
    normalized_entity_name("р.Батарейка-д/о «Просвещенец»"): "Батарейка - д. о. \"Просвещенец\"",
    normalized_entity_name("Саркандский район р.Теректи-с.Шатырбай"): "Теректы - с. Шатырбай",
    normalized_entity_name("Саркандский район р. Баскан –с. Екиаша"): "Баскан - с. Екиаша",
    normalized_entity_name("Аксуский район р. Аксу – ж/д ст. Матай"): "Аксу - ж. - д. ст. Матай",
    normalized_entity_name("Саркандский район р. Сарыкан –г.Сарканд"): "Сарыкан - г. Сарканд",
    normalized_entity_name("Каратальский район р. Каратал–г. Уштобе"): "Каратал - г. Уштобе",
    normalized_entity_name("Ескельдинский район р. Караой –г. Текели"): "Караой - г. Текели",
    normalized_entity_name("Ескельдинский район р. Шыжын –г. Текели"): "Шыжын - г. Текели",
    normalized_entity_name("Ескельдинский район р. Текели –г. Текели"): "Текели - г. Текели",
    normalized_entity_name("Кербулакский район р. Коксу –с.Коксу"): "Коксу - с. Коксу",
    normalized_entity_name("Кербулакский район р. Коктал –с.Аралтобе"): "Коктал - с. Аралтобе",
    normalized_entity_name("Кербулакский район р. Дос – ж/д ст.Айнабулак"): "Дос - ж.-д. ст. Айнабулак",
    normalized_entity_name("Алакольский район р. Тентек –а.Сапак"): "Тентек - а. Сапак",
    normalized_entity_name("Алакольский район р. Шынжалы –а.Акжар"): "Шынжалы - аул Акжар",
    normalized_entity_name("вдхр.Капшагай-г.Капшагай"): "Вдхр. Капшагайское - г.Капшагай",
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

    key = normalized_entity_name(name)
    normalized_type = str(entity_type or "").strip().casefold()
    if normalized_type == "reservoir":
        return _KAZHYDROMET_RESERVOIR_ALIASES.get(key, name)
    if normalized_type == "hydrological_station":
        return _KAZHYDROMET_STATION_ALIASES.get(key, name)
    return name
