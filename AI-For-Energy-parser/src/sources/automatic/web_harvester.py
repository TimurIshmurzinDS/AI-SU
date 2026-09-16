from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from datetime import date
from time import perf_counter

from src.sources.automatic.harvester import AutomaticHarvester
from src.sources.crawler.crawler import UniversalWebCrawler
from src.sources.connectors.web_registry import (
    WebConnectorRegistry,
)
from src.sources.temporal_window import clamp_to_current_window


ProgressCallback = Callable[[dict], None]
YEAR_RE = re.compile(r"(?<!\d)(20\d{2})(?!\d)")


class WebSourceHarvester:
    def __init__(
        self,
    ):
        self.registry = (
            WebConnectorRegistry()
        )

        self.crawler = (
            UniversalWebCrawler()
        )

    def crawl_source(
        self,
        source_name: str,
        *,
        max_depth: int = 1,
        max_pages: int = 25,
        max_resources: int = 200,
        request_interval_seconds: float = 0.75,
        respect_robots: bool = True,
    ):
        profile = self.registry.get(
            source_name
        )

        policy = profile.policy(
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

        return (
            self.crawler.crawl(
                source_name=(
                    profile.name
                ),
                seed_urls=list(
                    profile.seed_urls
                ),
                policy=policy,
                source_metadata={
                    **profile.metadata,
                    "source_profile":
                    profile.name,
                    "connector_kind":
                    profile.connector_kind,
                },
            )
        )

    @staticmethod
    def select_resources(
        resources,
        *,
        resource_kinds: set[str] | None,
        relevance_terms: set[str] | None = None,
        limit: int,
        start_date: date | None = None,
        end_date: date | None = None,
    ):
        selected = []
        normalized_terms = {
            term.strip().casefold()
            for term in (relevance_terms or set())
            if term and term.strip()
        }

        for resource in resources:
            kind = (
                resource.metadata
                .get(
                    "resource_kind"
                )
            )

            if (
                resource_kinds
                and kind
                not in resource_kinds
            ):
                continue

            if normalized_terms:
                haystack = " ".join(
                    part
                    for part in (
                        resource.url,
                        resource.source_page_url or "",
                        resource.label or "",
                    )
                    if part
                ).casefold()
                if not any(term in haystack for term in normalized_terms):
                    continue

            if start_date is not None and end_date is not None:
                if resource.publication_date is not None:
                    if not start_date <= resource.publication_date <= end_date:
                        continue
                else:
                    dated_text = " ".join(
                        part for part in (resource.url, resource.label or "") if part
                    )
                    explicit_years = {int(value) for value in YEAR_RE.findall(dated_text)}
                    if explicit_years and not any(
                        start_date.year <= year <= end_date.year
                        for year in explicit_years
                    ):
                        continue

            selected.append(
                resource
            )

            if len(
                selected
            ) >= limit:
                break

        return selected

    def harvest_source(
        self,
        source_name: str,
        *,
        max_depth: int = 1,
        max_pages: int = 25,
        max_resources: int = 100,
        request_interval_seconds: float = 0.75,
        respect_robots: bool = True,
        parse: bool = True,
        resource_kinds: set[str] | None = None,
        relevance_terms: set[str] | None = None,
        progress_callback: ProgressCallback | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
    ):
        start_date, end_date = clamp_to_current_window(start_date, end_date)
        # Discovery itself only downloads HTML pages. Give it enough capacity
        # to see useful resources before applying --kind. Otherwise images can
        # consume max_resources before the requested files are selected.
        discovery_resource_cap = max(
            100,
            int(
                max_resources
            )
            * 5,
        )

        run, manifest_path = (
            self.crawl_source(
                source_name,
                max_depth=max_depth,
                max_pages=max_pages,
                max_resources=(
                    discovery_resource_cap
                ),
                request_interval_seconds=(
                    request_interval_seconds
                ),
                respect_robots=(
                    respect_robots
                ),
            )
        )

        resources = (
            self.select_resources(
                run.resources,
                resource_kinds=(
                    resource_kinds
                ),
                relevance_terms=(
                    relevance_terms
                ),
                limit=max_resources,
                start_date=start_date,
                end_date=end_date,
            )
        )

        # V14.5E.4.1.2 STRICT GEM KZ HYDROPLANT FILTER
        if source_name == "gem-wiki":
            from src.sources.gem_wiki_kz_filter import (
                is_kazakhstan_hydroplant_resource,
            )
            resources = [
                item
                for item in resources
                if is_kazakhstan_hydroplant_resource(
                    url=str(getattr(item, "url", "") or ""),
                    title=str(
                        getattr(item, "title", "")
                        or getattr(item, "label", "")
                        or ""
                    ),
                    kind=str(getattr(item, "kind", "") or ""),
                )
            ]

        harvester = (
            AutomaticHarvester(
                request_interval_seconds=(
                    request_interval_seconds
                )
            )
        )

        results = []
        harvest_started = (
            perf_counter()
        )

        total = len(
            resources
        )

        for index, resource in enumerate(
            resources,
            start=1,
        ):
            kind = (
                resource.metadata
                .get(
                    "resource_kind",
                    "",
                )
            )

            event_base = {
                "index":
                index,

                "total":
                total,

                "url":
                resource.url,

                "label":
                resource.label,

                "kind":
                kind,

                "format":
                (
                    resource
                    .suspected_format
                ),
            }

            if progress_callback:
                progress_callback(
                    {
                        **event_base,
                        "event":
                        "start",
                        "parse":
                        parse,
                    }
                )

            item_started = (
                perf_counter()
            )

            try:
                chunk = harvester.harvest(
                    [
                        resource
                    ],
                    parse=parse,
                )

                elapsed = (
                    perf_counter()
                    - item_started
                )

                if chunk:
                    raw_item = (
                        chunk[
                            0
                        ]
                    )

                    if isinstance(
                        raw_item,
                        Mapping,
                    ):
                        item = dict(
                            raw_item
                        )
                    else:
                        item = {
                            "status":
                            "unknown",

                            "result":
                            str(
                                raw_item
                            ),
                        }
                else:
                    item = {
                        "status":
                        "failed",

                        "error":
                        (
                            "AutomaticHarvester "
                            "returned no result."
                        ),
                    }

                item[
                    "elapsed_seconds"
                ] = round(
                    elapsed,
                    3,
                )

                item[
                    "resource_kind"
                ] = kind

                item[
                    "label"
                ] = resource.label

                item.setdefault(
                    "url",
                    resource.url,
                )

                results.append(
                    item
                )

                if progress_callback:
                    progress_callback(
                        {
                            **event_base,
                            "event":
                            "done",

                            "status":
                            item.get(
                                "status"
                            ),

                            "asset_id":
                            item.get(
                                "asset_id"
                            ),

                            "parser":
                            item.get(
                                "parser"
                            ),

                            "elapsed_seconds":
                            item[
                                "elapsed_seconds"
                            ],

                            "error":
                            item.get(
                                "error"
                            ),
                        }
                    )

            except KeyboardInterrupt:
                elapsed = (
                    perf_counter()
                    - item_started
                )

                if progress_callback:
                    progress_callback(
                        {
                            **event_base,
                            "event":
                            "cancelled",

                            "elapsed_seconds":
                            round(
                                elapsed,
                                3,
                            ),
                        }
                    )

                raise

            except Exception as exc:
                elapsed = (
                    perf_counter()
                    - item_started
                )

                item = {
                    "status":
                    "failed",

                    "format":
                    resource
                    .suspected_format,

                    "parser":
                    "",

                    "asset_id":
                    "",

                    "url":
                    resource.url,

                    "resource_kind":
                    kind,

                    "label":
                    resource.label,

                    "elapsed_seconds":
                    round(
                        elapsed,
                        3,
                    ),

                    "error":
                    str(
                        exc
                    ),
                }

                results.append(
                    item
                )

                if progress_callback:
                    progress_callback(
                        {
                            **event_base,
                            "event":
                            "done",

                            "status":
                            "failed",

                            "asset_id":
                            None,

                            "parser":
                            None,

                            "elapsed_seconds":
                            item[
                                "elapsed_seconds"
                            ],

                            "error":
                            item[
                                "error"
                            ],
                        }
                    )

        harvest_seconds = (
            perf_counter()
            - harvest_started
        )

        return {
            "crawl":
            run,

            "manifest_path":
            manifest_path,

            "harvest_results":
            results,

            "selected_resources":
            len(
                resources
            ),

            "harvest_seconds":
            round(
                harvest_seconds,
                3,
            ),
        }
