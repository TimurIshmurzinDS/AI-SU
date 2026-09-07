from __future__ import annotations

import time
from collections import deque
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx

from src.sources.crawler.discovery import discover_from_html
from src.sources.crawler.models import (
    CrawlPolicy,
    CrawlRun,
    CrawlVisit,
)
from src.sources.crawler.robots import RobotsChecker
from src.sources.crawler.state import CrawlStateStore
from src.sources.crawler.urltools import (
    canonicalize_url,
    host_of,
    path_of,
)
from src.sources.models import DiscoveredResource


class UniversalWebCrawler:
    def __init__(
        self,
        *,
        state_store: CrawlStateStore | None = None,
    ):
        self.state_store = (
            state_store
            or CrawlStateStore()
        )

    def crawl(
        self,
        *,
        source_name: str,
        seed_urls: list[str],
        policy: CrawlPolicy,
        source_metadata: dict | None = None,
    ) -> tuple[
        CrawlRun,
        str,
    ]:
        if not seed_urls:
            raise ValueError(
                "At least one seed URL is required."
            )

        source_metadata = (
            source_metadata
            or {}
        )

        normalized_seeds = [
            canonicalize_url(
                url
            )
            for url in seed_urls
        ]

        if not policy.allowed_domains:
            policy = policy.model_copy(
                update={
                    "allowed_domains":
                    sorted(
                        {
                            host_of(
                                url
                            )
                            for url
                            in normalized_seeds
                            if host_of(
                                url
                            )
                        }
                    )
                }
            )

        run = CrawlRun(
            source_name=source_name,
            seed_urls=normalized_seeds,
            policy=policy,
        )

        robots = RobotsChecker(
            user_agent=(
                policy.user_agent
            ),
            timeout_seconds=(
                policy.timeout_seconds
            ),
        )

        queue = deque(
            (
                seed,
                0,
                None,
            )
            for seed
            in normalized_seeds
        )

        visited_urls: set[str] = set()
        emitted_keys: set[
            tuple[
                str,
                str,
            ]
        ] = set()

        with httpx.Client(
            follow_redirects=True,
            timeout=(
                policy.timeout_seconds
            ),
            headers={
                "User-Agent":
                policy.user_agent,
            },
        ) as client:
            while (
                queue
                and len(
                    run.visited
                )
                < policy.max_pages
                and len(
                    run.resources
                )
                < policy.max_resources
            ):
                (
                    requested_url,
                    depth,
                    discovered_from,
                ) = queue.popleft()

                requested_url = (
                    canonicalize_url(
                        requested_url
                    )
                )

                if requested_url in visited_urls:
                    continue

                visited_urls.add(
                    requested_url
                )

                if not self._allowed(
                    requested_url,
                    policy,
                ):
                    continue

                visit = CrawlVisit(
                    url=requested_url,
                    depth=depth,
                )

                if policy.respect_robots:
                    decision = (
                        robots.check(
                            requested_url
                        )
                    )

                    visit.robots_allowed = (
                        decision.allowed
                    )

                    if decision.warning:
                        run.warnings.append(
                            (
                                f"{requested_url}: "
                                f"{decision.warning}"
                            )
                        )

                    if not decision.allowed:
                        visit.error = (
                            "Blocked by robots.txt"
                        )

                        run.visited.append(
                            visit
                        )

                        continue

                try:
                    response = client.get(
                        requested_url
                    )

                    visit.status_code = (
                        response.status_code
                    )

                    response.raise_for_status()

                    final_url = (
                        canonicalize_url(
                            str(
                                response.url
                            )
                        )
                    )

                    visit.final_url = (
                        final_url
                    )

                    content_type = (
                        response.headers
                        .get(
                            "content-type",
                            "",
                        )
                        .split(
                            ";",
                            1,
                        )[
                            0
                        ]
                        .strip()
                        .casefold()
                    )

                    visit.content_type = (
                        content_type
                        or None
                    )

                    if (
                        content_type
                        not in {
                            "text/html",
                            "application/xhtml+xml",
                            "",
                        }
                    ):
                        self._emit(
                            run,
                            emitted_keys,
                            DiscoveredResource(
                                url=final_url,
                                source_page_url=(
                                    discovered_from
                                ),
                                label=None,
                                suspected_format=None,
                                metadata={
                                    **source_metadata,
                                    "connector":
                                    "universal_web_crawler",
                                    "resource_kind":
                                    "non_html_response",
                                    "crawl_depth":
                                    depth,
                                    "discovered_from":
                                    discovered_from,
                                    "content_type":
                                    content_type,
                                },
                            ),
                        )

                        run.visited.append(
                            visit
                        )

                        continue

                    discovery = (
                        discover_from_html(
                            response.text,
                            page_url=final_url,
                        )
                    )

                    visit.title = (
                        discovery.title
                    )

                    visit.discovered_links = (
                        len(
                            discovery.page_links
                        )
                        + len(
                            discovery.resources
                        )
                    )

                    before = len(
                        run.resources
                    )

                    if (
                        policy.include_html_pages
                        and (
                            policy.include_seed_page
                            or depth > 0
                        )
                    ):
                        self._emit(
                            run,
                            emitted_keys,
                            DiscoveredResource(
                                url=final_url,
                                source_page_url=(
                                    discovered_from
                                ),
                                label=(
                                    discovery.title
                                ),
                                suspected_format=(
                                    "html"
                                ),
                                metadata={
                                    **source_metadata,
                                    "connector":
                                    "universal_web_crawler",
                                    "resource_kind":
                                    "page_snapshot",
                                    "crawl_depth":
                                    depth,
                                    "discovered_from":
                                    discovered_from,
                                },
                            ),
                        )

                    if (
                        policy.include_download_links
                    ):
                        for item in (
                            discovery.resources
                        ):
                            if (
                                len(
                                    run.resources
                                )
                                >= policy
                                .max_resources
                            ):
                                break

                            self._emit(
                                run,
                                emitted_keys,
                                DiscoveredResource(
                                    url=item.url,
                                    source_page_url=(
                                        final_url
                                    ),
                                    label=(
                                        item.label
                                    ),
                                    suspected_format=(
                                        item
                                        .suspected_format
                                    ),
                                    metadata={
                                        **source_metadata,
                                        "connector":
                                        "universal_web_crawler",
                                        "resource_kind":
                                        item.kind,
                                        "crawl_depth":
                                        depth,
                                        "discovered_from":
                                        final_url,
                                        **item.metadata,
                                    },
                                ),
                            )

                    visit.emitted_resources = (
                        len(
                            run.resources
                        )
                        - before
                    )

                    if depth < policy.max_depth:
                        for link in (
                            discovery.page_links
                        ):
                            candidate = (
                                canonicalize_url(
                                    link.url
                                )
                            )

                            if (
                                candidate
                                not in visited_urls
                                and self._allowed(
                                    candidate,
                                    policy,
                                )
                            ):
                                queue.append(
                                    (
                                        candidate,
                                        depth + 1,
                                        final_url,
                                    )
                                )

                except Exception as exc:
                    visit.error = str(
                        exc
                    )

                run.visited.append(
                    visit
                )

                if (
                    queue
                    and policy
                    .request_interval_seconds
                    > 0
                ):
                    time.sleep(
                        policy
                        .request_interval_seconds
                    )

        run.finished_at = (
            datetime.now(
                timezone.utc
            )
        )

        manifest_path = (
            self.state_store
            .save(
                run
            )
        )

        return (
            run,
            str(
                manifest_path
            ),
        )

    def _emit(
        self,
        run: CrawlRun,
        emitted_keys: set[
            tuple[
                str,
                str,
            ]
        ],
        resource: DiscoveredResource,
    ):
        kind = (
            resource.metadata
            .get(
                "resource_kind",
                "",
            )
        )

        key = (
            canonicalize_url(
                resource.url
            ),
            str(
                kind
            ),
        )

        if key in emitted_keys:
            return

        emitted_keys.add(
            key
        )

        resource.url = key[0]

        run.resources.append(
            resource
        )

    def _allowed(
        self,
        url: str,
        policy: CrawlPolicy,
    ) -> bool:
        host = host_of(
            url
        )

        allowed_domains = {
            domain.casefold()
            for domain
            in policy.allowed_domains
        }

        if (
            allowed_domains
            and host
            not in allowed_domains
        ):
            return False

        prefixes = (
            policy.allowed_path_prefixes
        )

        if not prefixes:
            return True

        path = path_of(
            url
        )

        return any(
            path.startswith(
                prefix
            )
            for prefix
            in prefixes
        )
