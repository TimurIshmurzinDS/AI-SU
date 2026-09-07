from src.parsers.base import BaseParser
from src.web_assets.parser_bridge import ExistingParserBridge


def test_registered_parsers_use_inspect_extract_contract():
    bridge = ExistingParserBridge()
    registry = bridge._get_registry()

    assert registry.parsers

    for parser in registry.parsers:
        assert isinstance(parser, BaseParser)
        assert callable(getattr(parser, "inspect", None))
        assert callable(getattr(parser, "extract", None))
