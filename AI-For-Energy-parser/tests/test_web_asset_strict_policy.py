from src.web_assets.discovery import is_strict_data_asset

def test_images_are_not_strict_assets():
    assert not is_strict_data_asset(
        url="https://example.org/logo.png",
        classified_type="image",
    )
    assert not is_strict_data_asset(
        url="https://example.org/photo.webp",
        classified_type="image",
    )

def test_documents_are_strict_assets():
    assert is_strict_data_asset(
        url="https://example.org/report.pdf",
        classified_type="pdf",
    )
    assert is_strict_data_asset(
        url="https://example.org/data.xlsx",
        classified_type="excel",
    )
    assert is_strict_data_asset(
        url="https://example.org/archive.zip",
        classified_type="zip",
    )
