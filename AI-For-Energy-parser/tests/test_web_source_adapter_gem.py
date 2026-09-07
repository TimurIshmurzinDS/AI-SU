from src.web_assets.policies import get_policy
from src.web_assets.source_adapters.gem import GEMHydropowerDiscoveryAdapter

def test_gem_direct_xlsx():
    html = '<a href="https://globalenergymonitor.org/files/ght.xlsx">Download data</a>'
    result = GEMHydropowerDiscoveryAdapter().discover_from_html(
        html=html,
        parent_url="https://globalenergymonitor.org/projects/global-hydropower-tracker",
        policy=get_policy("gem-hydropower"),
    )
    assert len(result) == 1
    assert result[0].extension == ".xlsx"

def test_gem_extensionless_export_by_mime():
    html = '<a href="https://docs.google.com/spreadsheets/d/abc/export">Download dataset</a>'
    def inspector(url):
        return {
            "final_url": url,
            "content_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "classified_type": "excel",
        }
    result = GEMHydropowerDiscoveryAdapter().discover_from_html(
        html=html,
        parent_url="https://globalenergymonitor.org/projects/global-hydropower-tracker",
        policy=get_policy("gem-hydropower"),
        inspector=inspector,
    )
    assert len(result) == 1
    assert result[0].classified_type == "excel"
