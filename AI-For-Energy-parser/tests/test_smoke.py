from src.parsers.factory import build_default_registry


def test_registry():
    names = {parser.name for parser in build_default_registry().parsers}
    assert {"excel", "csv", "json", "xml", "html", "pdf", "text", "image", "geojson", "zip"} <= names
