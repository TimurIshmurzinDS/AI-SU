from src.web_assets.policies import get_policy
from src.web_assets.source_adapters.iha import IHAOutlookDiscoveryAdapter

def test_iha_direct_pdf():
    html = '<a href="https://cdn.prod.website-files.com/reports/world-hydropower-outlook-2025.pdf">Download publication</a>'
    result = IHAOutlookDiscoveryAdapter().discover_from_html(
        html=html,
        parent_url="https://www.hydropower.org/publications/2025-world-hydropower-outlook",
        policy=get_policy("iha-outlook-2025"),
    )
    assert len(result) == 1
    assert result[0].extension == ".pdf"

def test_iha_image_rejected():
    html = '<img src="https://cdn.prod.website-files.com/images/outlook-cover.webp">'
    result = IHAOutlookDiscoveryAdapter().discover_from_html(
        html=html,
        parent_url="https://www.hydropower.org/publications/2025-world-hydropower-outlook",
        policy=get_policy("iha-outlook-2025"),
    )
    assert result == []
