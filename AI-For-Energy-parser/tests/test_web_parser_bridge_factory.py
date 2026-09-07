from src.web_assets.parser_bridge import (
    ExistingParserBridge,
)


def test_parser_bridge_uses_default_factory_registry():
    bridge = ExistingParserBridge()

    registry = bridge._get_registry()

    assert len(
        registry.parsers
    ) > 0
