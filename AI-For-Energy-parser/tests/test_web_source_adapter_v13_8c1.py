from src.web_assets.policies import get_policy
from src.web_assets.source_adapters.gem import GEMHydropowerDiscoveryAdapter
from src.web_assets.source_adapters.iha import IHAOutlookDiscoveryAdapter

def test_gem_gated_form_classification():
    html = '<gem-download-form title="Download the Global Hydropower Tracker dataset" slugs="hydropower-tracker"></gem-download-form>'
    refs = GEMHydropowerDiscoveryAdapter().classify_gated_forms(
        html=html,
        parent_url="https://globalenergymonitor.org/projects/global-hydropower-tracker",
        policy=get_policy("gem-hydropower"),
    )
    assert len(refs) == 1
    assert refs[0].status == "REJECTED"
    assert refs[0].allowed_type is False
    assert refs[0].metadata["reference_status"] == "USER_GATED_DOWNLOAD_WORKFLOW"
    assert refs[0].metadata["requested_slugs"] == ["hydropower-tracker"]
    assert refs[0].metadata["automated_submission_allowed"] is False

def test_noise_filters():
    gem = GEMHydropowerDiscoveryAdapter()
    iha = IHAOutlookDiscoveryAdapter()
    assert gem._is_meaningful_reference_url("https://api.globalenergymonitor.org/download")
    assert not gem._is_meaningful_reference_url("https://www.facebook.com/sharer/sharer.php")
    assert not gem._is_meaningful_reference_url("https://api.globalenergymonitor.org/static/tool-analytics.js")
    assert iha._is_meaningful_reference_url("https://acrobat.adobe.com/id/urn:test")
    assert not iha._is_meaningful_reference_url("https://cdn.prod.website-files.com/x/download_24px.svg")
