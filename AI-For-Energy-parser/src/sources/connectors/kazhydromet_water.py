from __future__ import annotations

import calendar
import json
import re
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup, Tag

from src.sources.connectors.http import (
    GenericHTMLConnector,
    suspected_format_from_url,
)
from src.sources.models import DiscoveredResource
from src.sources.temporal_window import clamp_to_current_window


ECOLOGY_MONTHLY_URL = (
    "https://www.kazhydromet.kz/ru/ecology/"
    "ezhemesyachnyy-informacionnyy-byulleten-o-sostoyanii-okruzhayuschey-sredy"
)

MOUNTAIN_RIVERS_URL = (
    "https://www.kazhydromet.kz/ru/gidrologiya/"
    "gidrometeorologicheskaya-informaciya-po-gornym-rekam"
)

ENQUIRY_2_URL = "https://www.kazhydromet.kz/ru/enquiry_2"
INTERACTIVE_CARDS_URL = "https://www.kazhydromet.kz/ru/interactive_cards"
HYDROLOGY_MAP_PAGE_URL = (
    "https://www.kazhydromet.kz/ru/hydrological-monitoring/"
    "interaktivnaya-karta-gidrologicheskogo-monitoringa"
)
HYDROLOGY_MAP_APP_URL = "http://ecodata.kz:3838/app_dg_map_ru/"
ECOLOGY_MAP_APP_URL = "http://ecodata.kz:3838/app_dem_water_visual/"
ECOLOGY_MAP_LEGACY_URL = "http://apps.kazhydromet.kz:3838/app_dem_water_visual/"
HYDRO_DATABASE_URL = "https://meteo.kazhydromet.kz/database_hydro"


WATER_SOURCE_ENDPOINTS = {
    "enquiry_2": ENQUIRY_2_URL,
    "interactive_cards": INTERACTIVE_CARDS_URL,
    "hydrology_map_page": HYDROLOGY_MAP_PAGE_URL,
    "hydrology_map_app": HYDROLOGY_MAP_APP_URL,
    "ecology_map_app": ECOLOGY_MAP_APP_URL,
    "ecology_map_legacy": ECOLOGY_MAP_LEGACY_URL,
    "hydro_database": HYDRO_DATABASE_URL,
    "ecology_monthly": ECOLOGY_MONTHLY_URL,
    "mountain_rivers": MOUNTAIN_RIVERS_URL,
}


ECOLOGY_REGIONS = {
    "akmola_astana": {
        "name": "Astana / Akmola Region",
        "aliases": ("г. астана", "акмолинская", "акмолинской"),
        "covered_regions": ["akmola"],
    },
    "aktobe": {
        "name": "Aktobe Region",
        "aliases": ("актюбинская", "актюбинской"),
        "covered_regions": ["aktobe"],
    },
    "almaty_jetisu": {
        "name": "Almaty / Almaty Region / Jetisu",
        "aliases": (
            "алматы",
            "алматинская",
            "алматинской",
            "жетісу",
            "жетысу",
            "жетысуская",
        ),
        "covered_regions": ["almaty", "jetisu"],
    },
    "atyrau": {
        "name": "Atyrau Region",
        "aliases": ("атырауская", "атырауской"),
        "covered_regions": ["atyrau"],
    },
    "east_kazakhstan_abai": {
        "name": "East Kazakhstan / Abai Regions",
        "aliases": ("восточно-казахстанская", "восточно-казахстанской", "абайская", "область абай"),
        "covered_regions": ["east_kazakhstan", "abai"],
    },
    "karaganda_ulytau": {
        "name": "Karaganda / Ulytau Regions",
        "aliases": ("карагандинская", "карагандинской", "улытауская", "область улытау"),
        "covered_regions": ["karaganda", "ulytau"],
    },
    "kostanay": {
        "name": "Kostanay Region",
        "aliases": ("костанайская", "костанайской"),
        "covered_regions": ["kostanay"],
    },
    "kyzylorda": {
        "name": "Kyzylorda Region",
        "aliases": ("кызылординская", "кызылординской"),
        "covered_regions": ["kyzylorda"],
    },
    "mangystau": {
        "name": "Mangystau Region",
        "aliases": ("мангыстауская", "мангистауская", "мангистаусской"),
        "covered_regions": ["mangystau"],
    },
    "north_kazakhstan": {
        "name": "North Kazakhstan Region",
        "aliases": ("северо-казахстанская", "северо-казахстанской"),
        "covered_regions": ["north_kazakhstan"],
    },
    "pavlodar": {
        "name": "Pavlodar Region",
        "aliases": ("павлодарская", "павлодарской"),
        "covered_regions": ["pavlodar"],
    },
    "shymkent_turkistan": {
        "name": "Shymkent / Turkistan Region",
        "aliases": ("г. шымкент", "туркестанская", "туркестанской"),
        "covered_regions": ["turkistan"],
    },
    "west_kazakhstan": {
        "name": "West Kazakhstan Region",
        "aliases": ("западно-казахстанская", "западно-казахстанской"),
        "covered_regions": ["west_kazakhstan"],
    },
    "zhambyl": {
        "name": "Zhambyl",
        "aliases": (
            "жамбыл",
            "жамбылская",
            "жамбылской",
        ),
        "covered_regions": ["zhambyl"],
    },
}


RU_MONTHS = {
    "январь": 1,
    "января": 1,
    "февраль": 2,
    "февраля": 2,
    "март": 3,
    "марта": 3,
    "апрель": 4,
    "апреля": 4,
    "май": 5,
    "мая": 5,
    "июнь": 6,
    "июня": 6,
    "июль": 7,
    "июля": 7,
    "август": 8,
    "августа": 8,
    "сентябрь": 9,
    "сентября": 9,
    "октябрь": 10,
    "октября": 10,
    "ноябрь": 11,
    "ноября": 11,
    "декабрь": 12,
    "декабря": 12,
}


_COORD_PAIR = re.compile(
    r"(?<!\d)(4\d|5[0-5])\.(\d{3,})\s*[,; ]\s*"
    r"(4[5-9]|[5-8]\d)\.(\d{3,})(?!\d)"
)


class KazhydrometWaterConnector:
    """
    Discovery-only connector for additional Kazhydromet water products.

    V1 intentionally stops at source discovery / Bronze / generic parsing.
    It does not project ecology facts into Canonical/DWH/GraphDB yet.
    """

    name = "kazhydromet"

    @staticmethod
    def _temporal_window() -> tuple[date, date]:
        return date(date.today().year - 2, 1, 1), date.today()

    @classmethod
    def _clamp_window(
        cls,
        start_date: date | None,
        end_date: date | None,
    ) -> tuple[date, date]:
        return clamp_to_current_window(start_date, end_date)

    def __init__(self, *, timeout: float = 30.0):
        self.http = GenericHTMLConnector(timeout=timeout)
        self.timeout = timeout

    def available_ecology_regions(self) -> list[str]:
        return list(ECOLOGY_REGIONS)

    @staticmethod
    def _target_years(
        start_date: date | None,
        end_date: date | None,
    ) -> list[int]:
        if start_date and end_date:
            return list(range(start_date.year, end_date.year + 1))
        if start_date:
            return [start_date.year]
        if end_date:
            return [end_date.year]
        return [date.today().year]

    @staticmethod
    def _normalize_text(value: str | None) -> str:
        return " ".join((value or "").replace("\xa0", " ").lower().split())

    @classmethod
    def _matches_region(cls, label: str, region_key: str) -> bool:
        text = cls._normalize_text(label)
        aliases = ECOLOGY_REGIONS[region_key]["aliases"]
        return any(alias in text for alias in aliases)

    @staticmethod
    def _month_from_text(text: str | None) -> int | None:
        normalized = " ".join((text or "").replace("\xa0", " ").lower().split())
        for token, month in RU_MONTHS.items():
            if re.search(rf"\b{re.escape(token)}\b", normalized):
                return month
        return None

    @classmethod
    def _month_for_anchor(cls, anchor: Tag) -> int | None:
        # Ecology pages group links under month headings. Search backwards for
        # the nearest compact month label and avoid broad containers (body/div)
        # that may contain several months at once.
        checked = 0
        for previous in anchor.find_all_previous(True):
            checked += 1
            if checked > 120:
                break

            text = " ".join(
                previous.get_text(" ", strip=True)
                .replace("\xa0", " ")
                .lower()
                .split()
            )
            if not text or len(text) > 40:
                continue

            # Exact heading is the safest signal. We also accept heading tags
            # with short wrappers such as "Январь 2026".
            if text in RU_MONTHS:
                return RU_MONTHS[text]

            if previous.name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
                month = cls._month_from_text(text)
                if month is not None:
                    return month

        return None

    @staticmethod
    def _period_end(year: int, month: int) -> date:
        return date(year, month, calendar.monthrange(year, month)[1])

    @staticmethod
    def _is_document_href(href: str) -> bool:
        normalized = (href or "").strip().lower()
        if not normalized:
            return False

        parsed = urlparse(normalized)
        suffix = Path(parsed.path).suffix.lower()

        return (
            suffix in {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".csv"}
            or "/uploads/" in normalized
            or "/uploads/files_calendar/" in normalized
            or "/uploads/calendar/" in normalized
            or "/file/" in normalized
        )

    @classmethod
    def _region_context_for_anchor(
        cls,
        anchor: Tag,
        region_keys: list[str],
    ) -> tuple[str | None, str | None]:
        """
        Kazhydromet ecology rows use icon-only download/view links, while the
        visible region name is stored in a sibling element. Therefore
        anchor.get_text() is often empty. Walk through compact ancestors and
        use their visible row text as the label.
        """
        candidates: list[str] = []

        anchor_text = cls._normalize_text(
            anchor.get_text(" ", strip=True)
        )
        if anchor_text:
            candidates.append(anchor_text)

        node: Tag | None = anchor
        for _ in range(5):
            parent = node.parent if isinstance(node, Tag) else None
            if not isinstance(parent, Tag):
                break

            # Never use page-wide containers as region context. Otherwise a
            # Zhambyl icon link can accidentally inherit an Almaty label from
            # another row in the same page.
            if parent.name in {"html", "body", "main"}:
                break

            context = cls._normalize_text(
                parent.get_text(" ", strip=True)
            )
            if context and len(context) <= 320:
                candidates.append(context)

            if parent.name in {"tr", "li", "p", "td"} and context:
                break

            node = parent

        candidates = sorted(
            set(candidates),
            key=len,
        )

        for candidate in candidates:
            matched = [
                region_key
                for region_key in region_keys
                if cls._matches_region(candidate, region_key)
            ]
            if len(matched) == 1:
                return matched[0], candidate

        return None, None

    @classmethod
    def _month_for_node(cls, node: Tag) -> int | None:
        checked = 0

        for previous in node.find_all_previous(True):
            checked += 1
            if checked > 220:
                break

            text = cls._normalize_text(
                previous.get_text(" ", strip=True)
            )
            if not text or len(text) > 60:
                continue

            if text in RU_MONTHS:
                return RU_MONTHS[text]

            if previous.name in {
                "h1", "h2", "h3", "h4", "h5", "h6",
                "strong", "b",
            }:
                month = cls._month_from_text(text)
                if month is not None:
                    return month

        return None

    def _fetch_year_page(self, year: int) -> tuple[str, str]:
        """
        Kazhydromet has used both locale-prefixed and non-prefixed year routes.
        Try all known public shapes instead of silently depending on one.
        """
        candidates = [
            f"{ECOLOGY_MONTHLY_URL}/{year}",
            (
                "https://www.kazhydromet.kz/ecology/"
                "ezhemesyachnyy-informacionnyy-byulleten-"
                "o-sostoyanii-okruzhayuschey-sredy/"
                f"{year}"
            ),
        ]

        errors: list[str] = []

        for candidate in candidates:
            try:
                html, final_url = self.http.fetch_html(candidate)
            except Exception as exc:
                errors.append(
                    f"{candidate}: {type(exc).__name__}: {exc}"
                )
                continue

            normalized = self._normalize_text(
                BeautifulSoup(html, "lxml").get_text(" ", strip=True)
            )
            if any(month in normalized for month in RU_MONTHS):
                return html, final_url

        try:
            return self.http.fetch_html(
                ECOLOGY_MONTHLY_URL,
                params={"year": str(year)},
            )
        except Exception as exc:
            errors.append(
                f"{ECOLOGY_MONTHLY_URL}?year={year}: "
                f"{type(exc).__name__}: {exc}"
            )

        raise RuntimeError(
            "Could not fetch Kazhydromet ecology year page. "
            + " | ".join(errors)
        )

    def parse_ecology_html(
        self,
        html: str,
        *,
        page_url: str,
        year: int,
        regions: list[str],
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> list[DiscoveredResource]:
        """
        Parse monthly ecology bulletin links.

        The live Kazhydromet page keeps the visible region name and the
        download/view links as siblings. The <a> tags often contain only SVG
        icons, so matching only anchor text returns zero resources.
        """
        soup = BeautifulSoup(html, "lxml")
        resources: list[DiscoveredResource] = []
        seen: set[str] = set()

        for anchor in soup.find_all("a", href=True):
            href = str(anchor.get("href") or "").strip()

            if (
                not href
                or href.startswith("#")
                or href.lower().startswith("javascript:")
                or href.lower().startswith("mailto:")
                or not self._is_document_href(href)
            ):
                continue

            matched_region, label = self._region_context_for_anchor(
                anchor,
                regions,
            )
            if matched_region is None:
                continue

            absolute_url = urljoin(page_url, href)

            url_lower = absolute_url.lower()
            quarter_match = re.search(
                r"(?:kvartal|quarter)[_-]?([1-4])",
                url_lower,
            )

            metadata_period: dict[str, object]
            if quarter_match:
                quarter = int(quarter_match.group(1))
                start_month = 1 + (quarter - 1) * 3
                end_month = quarter * 3
                period_start = date(year, start_month, 1)
                publication_date = self._period_end(year, end_month)
                product_name = "surface_water_quality_quarterly"
                metadata_period = {
                    "report_year": year,
                    "report_quarter": quarter,
                    "period_type": "quarter",
                    "period_start": period_start.isoformat(),
                    "period_end": publication_date.isoformat(),
                }
            else:
                month = self._month_for_node(anchor)
                if month is None:
                    continue
                publication_date = self._period_end(year, month)
                product_name = "surface_water_quality_monthly"
                metadata_period = {
                    "report_year": year,
                    "report_month": month,
                    "period_type": "month",
                    "period_start": date(year, month, 1).isoformat(),
                    "period_end": publication_date.isoformat(),
                }

            if start_date and publication_date < start_date:
                continue
            if end_date and publication_date > end_date:
                continue
            if absolute_url in seen:
                continue

            region_spec = ECOLOGY_REGIONS[matched_region]
            seen.add(absolute_url)

            resources.append(
                DiscoveredResource(
                    url=absolute_url,
                    source_page_url=page_url,
                    label=label or region_spec["name"],
                    publication_date=publication_date,
                    region=region_spec["name"],
                    suspected_format=suspected_format_from_url(
                        absolute_url
                    ),
                    metadata={
                        "connector": self.name,
                        "kazhydromet_product": product_name,
                        "data_role": "observation",
                        "region_key": matched_region,
                        "covered_regions":
                        list(region_spec["covered_regions"]),
                        **metadata_period,
                        "discovery_strategy":
                        "region_row_plus_icon_link",
                    },
                )
            )

        resources.sort(
            key=lambda item: (
                item.publication_date or date.min,
                item.url,
            ),
            reverse=True,
        )
        return resources

    def discover_ecology(
        self,
        *,
        regions: list[str] | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        limit: int | None = None,
    ) -> list[DiscoveredResource]:
        region_keys = regions or list(ECOLOGY_REGIONS)
        unknown = [key for key in region_keys if key not in ECOLOGY_REGIONS]
        if unknown:
            raise ValueError(
                f"Unknown ecology regions: {unknown}. Available: {list(ECOLOGY_REGIONS)}"
            )

        resources: list[DiscoveredResource] = []
        seen: set[str] = set()

        for year in self._target_years(start_date, end_date):
            try:
                html, final_url = self._fetch_year_page(year)
            except Exception:
                continue
            for resource in self.parse_ecology_html(
                html,
                page_url=final_url,
                year=year,
                regions=region_keys,
                start_date=start_date,
                end_date=end_date,
            ):
                if resource.url in seen:
                    continue
                seen.add(resource.url)
                resources.append(resource)

        resources.sort(
            key=lambda item: (item.publication_date or date.min, item.url),
            reverse=True,
        )
        if limit is not None and limit > 0:
            return resources[:limit]
        return resources

    def discover_mountain_rivers(
        self,
        *,
        start_date: date | None = None,
        end_date: date | None = None,
        limit: int | None = None,
    ) -> list[DiscoveredResource]:
        # Reuse the generic date-aware discovery. The page itself publishes
        # dated links and contains Q/H/turbidity information during the mountain
        # river hazard season.
        resources = self.http.discover(
            MOUNTAIN_RIVERS_URL,
            region="Almaty / mountain rivers",
            start_date=start_date,
            end_date=end_date,
            limit=None,
        )
        # The page publishes both the original document and an Office Online
        # viewer URL. The viewer is only an HTML wrapper around the same DOCX
        # and must not become a second Bronze observation asset.
        resources = [
            resource
            for resource in resources
            if (
                (urlparse(resource.url).hostname or "").casefold()
                in {"kazhydromet.kz", "www.kazhydromet.kz"}
                and resource.suspected_format in {"pdf", "doc", "docx", "xls", "xlsx"}
            )
        ]
        for resource in resources:
            resource.metadata.update(
                {
                    "connector": self.name,
                    "kazhydromet_product": "mountain_rivers_hydrometeorology",
                    "data_role": "observation",
                    "covered_regions": ["almaty"],
                }
            )
        if limit is not None and limit > 0:
            return resources[:limit]
        return resources

    def discover_enquiry(self) -> list[DiscoveredResource]:
        return [
            DiscoveredResource(
                url=ENQUIRY_2_URL,
                source_page_url=ENQUIRY_2_URL,
                label="Kazhydromet surface-water enquiry / site registry",
                publication_date=None,
                region="Kazakhstan",
                suspected_format="html",
                metadata={
                    "connector": self.name,
                    "kazhydromet_product": "surface_water_site_registry",
                    "data_role": "master_data",
                    "covered_regions": ["almaty", "jetisu", "zhambyl"],
                },
            )
        ]

    def discover(
        self,
        *,
        product: str = "all",
        regions: list[str] | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        limit: int | None = None,
    ) -> list[DiscoveredResource]:
        start_date, end_date = self._clamp_window(start_date, end_date)
        normalized = product.strip().lower().replace("_", "-")
        resources: list[DiscoveredResource] = []

        if normalized in {"all", "ecology"}:
            resources.extend(
                self.discover_ecology(
                    regions=regions,
                    start_date=start_date,
                    end_date=end_date,
                    limit=None,
                )
            )

        if normalized in {"all", "mountain-rivers", "mountain"}:
            resources.extend(
                self.discover_mountain_rivers(
                    start_date=start_date,
                    end_date=end_date,
                    limit=None,
                )
            )

        if normalized in {"all", "enquiry", "registry"}:
            resources.extend(self.discover_enquiry())

        if normalized not in {
            "all",
            "ecology",
            "mountain-rivers",
            "mountain",
            "enquiry",
            "registry",
        }:
            raise ValueError(
                "Unknown product. Use all, ecology, mountain-rivers, or enquiry."
            )

        # De-duplicate and sort dated observations before master-data snapshots.
        dedup: dict[str, DiscoveredResource] = {}
        for resource in resources:
            dedup.setdefault(resource.url, resource)
        resources = list(dedup.values())
        resources.sort(
            key=lambda item: (
                item.publication_date is not None,
                item.publication_date or date.min,
                item.url,
            ),
            reverse=True,
        )
        if limit is not None and limit > 0:
            return resources[:limit]
        return resources

    @staticmethod
    def _extract_coordinate_candidates(text: str) -> list[dict]:
        found: list[dict] = []
        seen: set[tuple[float, float]] = set()

        for match in _COORD_PAIR.finditer(text):
            latitude = float(f"{match.group(1)}.{match.group(2)}")
            longitude = float(f"{match.group(3)}.{match.group(4)}")
            key = (latitude, longitude)
            if key in seen:
                continue
            seen.add(key)
            left = max(0, match.start() - 90)
            right = min(len(text), match.end() + 90)
            found.append(
                {
                    "latitude": latitude,
                    "longitude": longitude,
                    "evidence": " ".join(text[left:right].split()),
                }
            )
        return found[:500]

    @staticmethod
    def _page_structure(html: str, page_url: str) -> dict:
        soup = BeautifulSoup(html, "lxml")

        scripts = []
        for script in soup.find_all("script"):
            src = str(script.get("src") or "").strip()
            if src:
                scripts.append(urljoin(page_url, src))

        iframes = []
        for iframe in soup.find_all("iframe"):
            src = str(iframe.get("src") or "").strip()
            if src:
                iframes.append(urljoin(page_url, src))

        forms = []
        for form in soup.find_all("form"):
            forms.append(
                {
                    "method": str(form.get("method") or "GET").upper(),
                    "action": urljoin(page_url, str(form.get("action") or "")),
                    "fields": sorted(
                        {
                            str(tag.get("name"))
                            for tag in form.find_all(["input", "select", "textarea"])
                            if tag.get("name")
                        }
                    ),
                }
            )

        selects = []
        for select in soup.find_all("select"):
            options = []
            for option in select.find_all("option")[:250]:
                options.append(
                    {
                        "value": str(option.get("value") or ""),
                        "label": option.get_text(" ", strip=True),
                    }
                )
            selects.append(
                {
                    "name": select.get("name"),
                    "id": select.get("id"),
                    "options": options,
                }
            )

        interesting_links = []
        keywords = ("json", "geojson", "csv", "api", "hydro", "water", "station", "post", "map", "download")
        for anchor in soup.find_all("a", href=True):
            href = urljoin(page_url, str(anchor.get("href") or ""))
            label = anchor.get_text(" ", strip=True)
            haystack = f"{href} {label}".lower()
            if any(keyword in haystack for keyword in keywords):
                interesting_links.append({"url": href, "label": label})

        return {
            "title": soup.title.get_text(" ", strip=True) if soup.title else None,
            "scripts": sorted(set(scripts)),
            "iframes": sorted(set(iframes)),
            "forms": forms,
            "selects": selects,
            "interesting_links": interesting_links[:300],
            "coordinate_candidates": KazhydrometWaterConnector._extract_coordinate_candidates(html),
        }

    def probe_sources(
        self,
        *,
        output_dir: Path = Path("storage/discovery/kazhydromet_water"),
        save_html: bool = True,
    ) -> dict:
        output_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        items = []

        headers = {
            "User-Agent": "HydroDataPlatform/0.1 (+research ingestion)",
        }
        with httpx.Client(
            follow_redirects=True,
            timeout=self.timeout,
            headers=headers,
        ) as client:
            for source_key, url in WATER_SOURCE_ENDPOINTS.items():
                record = {
                    "source_key": source_key,
                    "url": url,
                    "status": "FAILED",
                }
                try:
                    response = client.get(url)
                    record.update(
                        {
                            "status_code": response.status_code,
                            "final_url": str(response.url),
                            "content_type": response.headers.get("content-type"),
                            "content_length": len(response.content),
                        }
                    )
                    response.raise_for_status()
                    record["status"] = "SUCCESS"

                    content_type = (response.headers.get("content-type") or "").lower()
                    is_text = "text" in content_type or "html" in content_type or not content_type
                    if is_text:
                        html = response.text
                        record["page"] = self._page_structure(html, str(response.url))
                        if save_html:
                            safe = re.sub(r"[^a-z0-9_-]+", "_", source_key.lower())
                            html_path = output_dir / f"{stamp}_{safe}.html"
                            html_path.write_text(html, encoding="utf-8")
                            record["html_path"] = str(html_path)
                except Exception as exc:
                    record["error"] = f"{type(exc).__name__}: {exc}"
                items.append(record)

        report = {
            "generated_at": datetime.now().isoformat(),
            "sources": items,
        }
        report_path = output_dir / f"probe_{stamp}.json"
        report_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        report["report_path"] = str(report_path)
        return report
