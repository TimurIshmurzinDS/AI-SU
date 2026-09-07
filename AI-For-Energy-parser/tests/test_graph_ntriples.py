from src.graph.ntriples import (
    literal,
    triple,
)


def test_literal_escapes_quotes_and_unicode():
    value = literal(
        'Аса "өз."'
    )

    assert value.startswith(
        '"'
    )

    assert '\\"' in value
    assert "Аса" in value


def test_ntriple_direct_edge():
    line = triple(
        "https://example.org/a",
        "https://example.org/p",
        "https://example.org/b",
    )

    assert line == (
        "<https://example.org/a> "
        "<https://example.org/p> "
        "<https://example.org/b> ."
    )
