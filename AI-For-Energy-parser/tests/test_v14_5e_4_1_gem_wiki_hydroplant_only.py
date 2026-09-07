from src.sources.gem_wiki_kz_filter import is_kazakhstan_hydroplant_resource
from src.sources.connectors.web_registry import WebConnectorRegistry


def test_kz_category_allowed():
    assert is_kazakhstan_hydroplant_resource(
        url="https://www.gem.wiki/Category%3AHydroelectric_power_plants_in_Kazakhstan",
        title="Category:Hydroelectric power plants in Kazakhstan",
        kind="page_snapshot",
    )


def test_kz_hydroplant_pages_allowed():
    for slug in (
        "Bukhtarma_hydroelectric_plant",
        "Kapshagay_hydroelectric_plant",
    ):
        assert is_kazakhstan_hydroplant_resource(
            url=f"https://www.gem.wiki/{slug}",
            title=slug.replace("_", " "),
            kind="page_snapshot",
        )


def test_noise_denied():
    for url in (
        "https://www.gem.wiki/Main_Page",
        "https://www.gem.wiki/Category:Coal_Issues",
        "https://www.gem.wiki/Category:Gas_plants",
        "https://www.gem.wiki/Category:Steel_plants",
        "https://www.gem.wiki/Category:Fracking",
        "https://www.gem.wiki/Help:Quick_guide_to_editing",
        "https://www.gem.wiki/w/public_assets/main/GEMWIKIlogo_V2.png",
    ):
        assert not is_kazakhstan_hydroplant_resource(
            url=url,
            title=url.rsplit("/", 1)[-1],
            kind="page_snapshot",
        )


def test_external_download_denied():
    assert not is_kazakhstan_hydroplant_resource(
        url="https://www.power-technology.com/data-insights/power-plant-profile-kapshagay-kazakhstan/",
        title="Kapshagay Kazakhstan",
        kind="download_link",
    )


def test_registry_scope_is_kazakhstan_hydroplant_only():
    profile = WebConnectorRegistry().get("gem-wiki")
    assert profile.seed_urls == (
        "https://www.gem.wiki/Category%3AHydroelectric_power_plants_in_Kazakhstan",
    )
    assert profile.metadata.get("scope") == "kazakhstan_hydroplant_only"
