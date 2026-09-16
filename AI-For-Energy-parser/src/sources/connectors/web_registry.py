from __future__ import annotations

from dataclasses import dataclass, field

from src.sources.crawler.models import CrawlPolicy


@dataclass(frozen=True)
class WebSourceProfile:
    name: str
    label: str
    seed_urls: tuple[str, ...]
    allowed_domains: tuple[str, ...]
    allowed_path_prefixes: tuple[str, ...] = ()
    connector_kind: str = "generic"
    metadata: dict = field(
        default_factory=dict
    )

    def policy(
        self,
        *,
        max_depth: int = 1,
        max_pages: int = 25,
        max_resources: int = 200,
        request_interval_seconds: float = 0.75,
        respect_robots: bool = True,
    ) -> CrawlPolicy:
        return CrawlPolicy(
            allowed_domains=list(
                self.allowed_domains
            ),
            allowed_path_prefixes=list(
                self.allowed_path_prefixes
            ),
            max_depth=max_depth,
            max_pages=max_pages,
            max_resources=max_resources,
            request_interval_seconds=(
                request_interval_seconds
            ),
            respect_robots=(
                respect_robots
            ),
        )


WEB_SOURCES = {
    "data-egov-water": WebSourceProfile(
        name="data-egov-water",
        label="Kazakhstan Open Data - water datasets",
        seed_urls=(
            "https://data.egov.kz/datasets/search?text=%D0%9A%D0%B0%D0%B7%D0%B2%D0%BE%D0%B4%D1%85%D0%BE%D0%B7",
            "https://data.egov.kz/datasets/view?index=su_zhinaudyn_negizgi_korsetkis",
        ),
        allowed_domains=("data.egov.kz",),
        allowed_path_prefixes=("/datasets/search", "/datasets/view"),
        metadata={"organization": "data.egov.kz", "source_category": "water_public_data"},
    ),
    "samruk-energy-hydro": WebSourceProfile(
        name="samruk-energy-hydro",
        label="Samruk-Energy - public hydropower indicators",
        seed_urls=("https://samruk-energy.kz/ru/press-center/vse-novosti/2002-klyuchevye-proizvodstvennye-pokazateli-ao-samruk-energo-za-2024-god",),
        allowed_domains=("samruk-energy.kz", "www.samruk-energy.kz"),
        allowed_path_prefixes=("/ru/press-center/vse-novosti/2002-klyuchevye-proizvodstvennye-pokazateli-ao-samruk-energo-za-2024-god",),
        metadata={"organization": "Samruk-Energy", "source_category": "hydropower_public_indicators"},
    ),
    "korem-hydro-auctions": WebSourceProfile(
        name="korem-hydro-auctions",
        label="KOREM - hydropower auction results",
        seed_urls=("https://www.korem.kz/ru/news/novosti/3334",),
        allowed_domains=("www.korem.kz", "korem.kz"),
        allowed_path_prefixes=("/ru/news/novosti/3334",),
        metadata={"organization": "KOREM", "source_category": "hydropower_auction"},
    ),
    "kegoc": WebSourceProfile(
        name="kegoc",
        label=(
            "KEGOC - Kazakhstan electricity"
        ),
        seed_urls=(
            "https://www.kegoc.kz/ru/electric-power/"
            "elektroenergetika-kazakhstana/",
            "https://www.kegoc.kz/ru/electric-power/"
            "natsionalnaya-energosistema/",
            "https://www.kegoc.kz/ru/about/struktura-kompanii/"
            "filialy-mes/",
        ),
        allowed_domains=(
            "www.kegoc.kz",
            "kegoc.kz",
        ),
        # V13.0.1 deliberately keeps page traversal on this data page.
        # Attachments referenced by the page may still live under /upload/.
        allowed_path_prefixes=(
            "/ru/electric-power/"
            "elektroenergetika-kazakhstana/",
            "/ru/electric-power/"
            "natsionalnaya-energosistema/",
            "/ru/about/struktura-kompanii/filialy-mes/",
        ),
        metadata={
            "organization":
            "KEGOC",

            "country":
            "Kazakhstan",

            "source_category":
            "electricity_system",
        },
    ),

    "gem-hydropower": WebSourceProfile(
        name="gem-hydropower",
        label=(
            "Global Energy Monitor - "
            "Global Hydropower Tracker"
        ),
        seed_urls=(
            "https://globalenergymonitor.org/"
            "projects/global-hydropower-tracker",
        ),
        allowed_domains=(
            "globalenergymonitor.org",
            "www.globalenergymonitor.org",
        ),
        # Do not drift from hydropower into oil/gas/coal tracker pages.
        allowed_path_prefixes=(
            "/projects/global-hydropower-tracker",
        ),
        metadata={
            "organization":
            "Global Energy Monitor",

            "source_category":
            "hydropower_dataset",
        },
    ),

    "iha-outlook-2025": WebSourceProfile(
        name="iha-outlook-2025",
        label=(
            "International Hydropower Association - "
            "2025 World Hydropower Outlook"
        ),
        seed_urls=(
            "https://www.hydropower.org/publications/"
            "2025-world-hydropower-outlook",
        ),
        allowed_domains=(
            "www.hydropower.org",
            "hydropower.org",
        ),
        allowed_path_prefixes=(
            "/publications/"
            "2025-world-hydropower-outlook",
        ),
        metadata={
            "organization":
            "International Hydropower Association",

            "source_category":
            "hydropower_report",
        },
    ),

    "gem-wiki": WebSourceProfile(
        name="gem-wiki",
        label=(
            "Global Energy Monitor Wiki - Hydropower"
        ),
        # V14.5E.2: do not start from Main_Page. That page fans out into
        # coal/gas/oil/steel. MediaWiki search result pages give the crawler
        # hydropower-specific neighborhoods while still using the generic
        # crawler and robots/domain policy.
        seed_urls=(
            "https://www.gem.wiki/Category%3AHydroelectric_power_plants_in_Kazakhstan",
        ),
        allowed_domains=(
            "www.gem.wiki",
            "gem.wiki",
        ),
        connector_kind=(
            "mediawiki"
        ),
        metadata={
            "organization":
            "Global Energy Monitor",

            "source_category":
            "hydropower_knowledge_wiki",
            "scope": "kazakhstan_hydroplant_only",
        },
    ),
}


class WebConnectorRegistry:
    def names(
        self,
    ) -> list[str]:
        return sorted(
            WEB_SOURCES
        )

    def get(
        self,
        name: str,
    ) -> WebSourceProfile:
        key = name.strip().casefold()

        if key not in WEB_SOURCES:
            raise KeyError(
                f"Unknown web source: {name}. "
                f"Available: {self.names()}"
            )

        return WEB_SOURCES[
            key
        ]
