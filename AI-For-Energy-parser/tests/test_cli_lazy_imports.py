from pathlib import Path


def test_cli_does_not_eagerly_import_processing_service():
    text = (
        Path("src/cli.py")
        .read_text(
            encoding="utf-8"
        )
    )

    before_helper = text.split(
        "def _processing_service_cls():",
        1,
    )[0]

    assert (
        "from src.processing.service import ProcessingService"
        not in before_helper
    )


def test_cli_uses_lazy_processing_helper():
    text = (
        Path("src/cli.py")
        .read_text(
            encoding="utf-8"
        )
    )

    assert (
        "def _processing_service_cls():"
        in text
    )
