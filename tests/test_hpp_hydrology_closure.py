from scripts.build_hpp_hydrology_closure import _link_id, _station_role


def test_station_role_requires_explicit_hpp_identity_and_direction():
    assert _station_role(
        "Kapshagay HPP upstream gauge",
        ["Kapshagay HPP"],
    ) == ("UPSTREAM", "EXPLICIT_STATION_LABEL")
    assert _station_role(
        "Капшагайская ГЭС — ниже",
        ["Капшагайская ГЭС"],
    ) == ("DOWNSTREAM", "EXPLICIT_STATION_LABEL")
    assert _station_role(
        "Иле — выше города",
        ["Капшагайская ГЭС"],
    ) == ("RELATED_SAME_RIVER", "SHARED_SOURCE_BACKED_CANONICAL_RIVER")


def test_link_id_is_deterministic_and_order_sensitive():
    first = _link_id("hpp", "station", "river")
    assert first == _link_id("hpp", "station", "river")
    assert first != _link_id("station", "hpp", "river")
