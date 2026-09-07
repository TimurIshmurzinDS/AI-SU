from src.web_assets.discovery import is_noise_asset_url

def test_noise_urls():
    assert is_noise_asset_url("https://example.org/public/img/favicon/favicon-32x32.png")
    assert is_noise_asset_url("https://example.org/themes/custom/site/images/logo.svg")
    assert is_noise_asset_url("https://example.org/manifest.json")
    assert is_noise_asset_url("https://example.org/article/,https:/example.org/file.png")

def test_real_data_urls():
    assert not is_noise_asset_url("https://example.org/upload/reports/hydropower-2026.pdf")
    assert not is_noise_asset_url("https://example.org/data/global-hydropower-tracker.xlsx")
