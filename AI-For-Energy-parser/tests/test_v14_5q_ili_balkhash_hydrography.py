from src.hydrography.ili_balkhash import (
    ENTITY_SEEDS,
    HPP_RESERVOIR_LINKS,
    RELATION_SEEDS,
    SOURCES,
)


def test_core_balkhash_feeders_are_present():
    triples = {
        (
            subject,
            predicate,
            object_,
        )
        for (
            subject,
            predicate,
            object_,
            _,
        )
        in RELATION_SEEDS
    }

    for river in (
        "Ili River",
        "Karatal River",
        "Aksu River",
        "Lepsy River",
    ):
        assert (
            river,
            "FLOWS_INTO",
            "Lake Balkhash",
        ) in triples


def test_major_ili_tributaries_are_present():
    triples = {
        (
            subject,
            predicate,
            object_,
        )
        for (
            subject,
            predicate,
            object_,
            _,
        )
        in RELATION_SEEDS
    }

    for river in (
        "Charyn River",
        "Shelek River",
        "Turgen River",
        "Issyk River",
        "Talgar River",
        "Kaskelen River",
        "Kurty River",
        "Khorgos River",
        "Usek River",
        "Borokhudzir River",
    ):
        assert (
            river,
            "TRIBUTARY_OF",
            "Ili River",
        ) in triples


def test_reservoir_topology_is_source_backed():
    triples = {
        (
            subject,
            predicate,
            object_,
        ):
            source_keys
        for (
            subject,
            predicate,
            object_,
            source_keys,
        )
        in RELATION_SEEDS
    }

    assert (
        "Kapshagay Reservoir",
        "LOCATED_ON",
        "Ili River",
    ) in triples

    assert (
        "Bartogay Reservoir",
        "LOCATED_ON",
        "Shelek River",
    ) in triples

    assert (
        "Bestyubinsk Reservoir",
        "LOCATED_ON",
        "Charyn River",
    ) in triples

    for source_keys in triples.values():
        assert source_keys
        assert all(
            key in SOURCES
            for key in source_keys
        )


def test_no_coordinates_are_seeded():
    assert not any(
        hasattr(seed, "latitude")
        or hasattr(seed, "longitude")
        for seed in ENTITY_SEEDS
    )


def test_hpp_reservoir_links_have_sources():
    assert HPP_RESERVOIR_LINKS

    for _, _, source_keys in HPP_RESERVOIR_LINKS:
        assert source_keys
        assert all(
            key in SOURCES
            for key in source_keys
        )
