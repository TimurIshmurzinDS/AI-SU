from __future__ import annotations

from datetime import date
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from src.sources.connectors.http import GenericHTMLConnector
from src.sources.models import DiscoveredResource
from src.sources.temporal_window import clamp_to_current_window


REGION_PAGES = {
    "almaty": {
        "name": "Almaty",
        "url": (
            "https://www.kazhydromet.kz/ru/gidrologiya/"
            "g-almaty-i-almatinskaya-oblast"
        ),
    },
    "zhambyl": {
        "name": "Zhambyl",
        "url": (
            "https://www.kazhydromet.kz/ru/gidrologiya/"
            "zhambylskaya-oblast"
        ),
    },
    "jetisu": {
        "name": "Jetisu",
        "url": (
            "https://www.kazhydromet.kz/ru/gidrologiya/"
            "oblast-zhet-su"
        ),
    },
    "karaganda": {
        "name": "Karaganda",
        "url": (
            "https://www.kazhydromet.kz/ru/gidrologiya/"
            "karagandinskaya-oblast"
        ),
    },
}


class KazhydrometConnector:
    """
    Discovery of regional hydrological bulletins.

    Site-specific concerns live here; PDF parsing remains generic.
    """

    name = "kazhydromet"

    def __init__(self):
        self.http = GenericHTMLConnector()

    def available_regions(
        self,
    ) -> list[str]:
        return list(REGION_PAGES)

    def discover(
        self,
        *,
        regions: list[str] | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        limit: int | None = None,
    ) -> list[DiscoveredResource]:
        start_date, end_date = clamp_to_current_window(start_date, end_date)
        region_keys = (
            regions
            or list(REGION_PAGES)
        )

        unknown = [
            key
            for key in region_keys
            if key not in REGION_PAGES
        ]

        if unknown:
            raise ValueError(
                f"Unknown Kazhydromet regions: "
                f"{unknown}. Available: "
                f"{list(REGION_PAGES)}"
            )

        target_years: set[int] = set()

        if start_date and end_date:
            target_years = set(
                range(
                    start_date.year,
                    end_date.year + 1,
                )
            )
        elif start_date:
            target_years = {
                start_date.year
            }
        elif end_date:
            target_years = {
                end_date.year
            }

        all_resources: list[
            DiscoveredResource
        ] = []

        seen_urls: set[str] = set()

        for region_key in region_keys:
            spec = REGION_PAGES[
                region_key
            ]

            region_name = spec["name"]
            base_url = spec["url"]

            html, final_url = (
                self.http.fetch_html(
                    base_url
                )
            )

            page_candidates: list[
                tuple[
                    str,
                    dict | None,
                    str | None,
                    int | None,
                ]
            ] = [
                (
                    final_url,
                    None,
                    html,
                    None,
                )
            ]

            soup = BeautifulSoup(
                html,
                "lxml",
            )

            for select in soup.find_all(
                "select"
            ):
                select_name = (
                    select.get("name")
                )

                for option in (
                    select.find_all("option")
                ):
                    raw_value = str(
                        option.get("value")
                        or ""
                    ).strip()

                    label = option.get_text(
                        " ",
                        strip=True,
                    )

                    year = None

                    for candidate in (
                        raw_value,
                        label,
                    ):
                        try:
                            parsed = int(
                                candidate
                            )

                            if (
                                2000
                                <= parsed
                                <= 2100
                            ):
                                year = parsed
                                break

                        except (
                            TypeError,
                            ValueError,
                        ):
                            continue

                    if year is None:
                        continue

                    if (
                        target_years
                        and year
                        not in target_years
                    ):
                        continue

                    if raw_value.startswith(
                        (
                            "http://",
                            "https://",
                            "/",
                        )
                    ):
                        page_candidates.append(
                            (
                                urljoin(
                                    final_url,
                                    raw_value,
                                ),
                                None,
                                None,
                                year,
                            )
                        )

                    elif select_name:
                        page_candidates.append(
                            (
                                final_url,
                                {
                                    select_name:
                                    raw_value
                                    or str(year)
                                },
                                None,
                                year,
                            )
                        )

                    else:
                        page_candidates.append(
                            (
                                final_url,
                                {
                                    "year":
                                    raw_value
                                    or str(year)
                                },
                                None,
                                year,
                            )
                        )

            # Verified Kazhydromet archive route /{year}.
            if target_years:
                for year in sorted(target_years):
                    page_candidates.append(
                        (
                            f"{base_url.rstrip('/')}/{year}",
                            None,
                            None,
                            year,
                        )
                    )

            # Fallback query variants.
            if target_years:
                for year in sorted(
                    target_years
                ):
                    page_candidates.append(
                        (
                            final_url,
                            {
                                "year":
                                str(year)
                            },
                            None,
                            year,
                        )
                    )

            seen_page_requests: set[
                tuple[
                    str,
                    tuple[
                        tuple[str, str],
                        ...
                    ],
                ]
            ] = set()

            for (
                page_url,
                params,
                cached_html,
                candidate_year,
            ) in page_candidates:
                key = (
                    page_url,
                    tuple(
                        sorted(
                            (
                                params
                                or {}
                            ).items()
                        )
                    ),
                )

                if (
                    key
                    in seen_page_requests
                ):
                    continue

                seen_page_requests.add(
                    key
                )

                try:
                    if (
                        cached_html
                        is not None
                    ):
                        candidate_html = (
                            cached_html
                        )
                        candidate_final_url = (
                            page_url
                        )
                    else:
                        (
                            candidate_html,
                            candidate_final_url,
                        ) = (
                            self.http.fetch_html(
                                page_url,
                                params=params,
                            )
                        )

                except Exception:
                    continue

                # If no explicit candidate year is known, use the single
                # requested year when the query window is within one year.
                default_year = (
                    candidate_year
                )

                resources = (
                    self.http.parse_html(
                        candidate_html,
                        page_url=(
                            candidate_final_url
                        ),
                        region=region_name,
                        include_date_links=True,
                        direct_files_only=False,
                        start_date=start_date,
                        end_date=end_date,
                        default_year=(
                            default_year
                        ),
                        # Date-bounded Kazhydromet discovery must never
                        # silently include undated files.
                        include_undated=False,
                    )
                )

                for resource in resources:
                    parsed_resource = urlparse(resource.url)
                    if (
                        parsed_resource.hostname is None
                        or not parsed_resource.hostname.casefold().endswith(
                            "kazhydromet.kz"
                        )
                        or resource.suspected_format
                        not in {"pdf", "doc", "docx", "xls", "xlsx"}
                    ):
                        continue

                    if (
                        resource.url
                        in seen_urls
                    ):
                        continue

                    resource.metadata.update(
                        {
                            "connector":
                            self.name,
                            "region_key":
                            region_key,
                            "region_page":
                            final_url,
                            "candidate_year":
                            candidate_year,
                            "kazhydromet_product":
                            "hydrology_daily",
                            "data_role":
                            "observation",
                        }
                    )

                    seen_urls.add(
                        resource.url
                    )

                    all_resources.append(
                        resource
                    )

        # Newest first: current data has priority.
        all_resources.sort(
            key=lambda item: (
                item.publication_date
                is not None,
                item.publication_date
                or date.min,
                item.region
                or "",
                item.url,
            ),
            reverse=True,
        )

        if (
            limit is not None
            and limit > 0
        ):
            return all_resources[
                :limit
            ]

        return all_resources
