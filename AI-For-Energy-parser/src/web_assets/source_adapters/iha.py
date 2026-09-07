from __future__ import annotations

import httpx

from src.web_assets.source_adapters.base import (
    SourceSpecificDiscoveryAdapter,
)
from src.web_assets.source_adapters.workflow import (
    PublicWorkflowResolver,
)


class IHAOutlookDiscoveryAdapter(
    SourceSpecificDiscoveryAdapter
):
    name = "iha_outlook_v13_8b"

    SOURCE_NAME = "iha-outlook-2025"

    DISCOVERY_PAGES = (
        "https://www.hydropower.org/publications/2025-world-hydropower-outlook",
        "https://www.hydropower.org/resources/publications",
    )

    def supports(
        self,
        source_name: str,
    ) -> bool:
        return (
            source_name
            == self.SOURCE_NAME
        )

    @staticmethod
    def _fetch_html(
        url: str,
    ) -> tuple[str, str]:
        with httpx.Client(
            timeout=httpx.Timeout(
                connect=8.0,
                read=20.0,
                write=20.0,
                pool=8.0,
            ),
            follow_redirects=True,
            headers={
                "User-Agent":
                "HydroDataPlatform/13.8B (+research data ingestion)",
            },
        ) as client:
            response = client.get(
                url
            )

            response.raise_for_status()

        return (
            response.text,
            str(response.url),
        )


    def discover_from_html(
        self,
        *,
        html: str,
        parent_url: str,
        policy,
        inspector=None,
    ):
        """
        Backward-compatible V13.8A helper.

        Only strict data/document assets are returned.
        Images/static assets remain excluded.
        """
        from src.web_assets.source_adapters.common import (
            extract_candidate_strings,
            looks_like_download_candidate,
            normalize_url,
            to_asset,
            dedup_assets,
            inspect_public_url,
        )

        from urllib.parse import urlparse

        if inspector is None:
            inspector = inspect_public_url

        allowed_hosts = {
            "hydropower.org",
            "www.hydropower.org",
            "cdn.prod.website-files.com",
            "assets-global.website-files.com",
            "acrobat.adobe.com",
            "documentcloud.adobe.com",
        }

        output = []

        for raw in extract_candidate_strings(
            html
        ):
            url = normalize_url(
                raw,
                parent_url,
            )

            if not url:
                continue

            host = (
                urlparse(url).hostname
                or ""
            ).lower().rstrip(".")

            if host not in allowed_hosts:
                continue

            if not looks_like_download_candidate(
                raw,
                (
                    "2025 World "
                    "Hydropower Outlook"
                ),
            ):
                continue

            direct = to_asset(
                policy=policy,
                parent_url=parent_url,
                child_url=url,
                discovery_method=(
                    "iha_source_specific_direct"
                ),
            )

            if direct is not None:
                output.append(
                    direct
                )
                continue

            try:
                inspected = inspector(
                    url
                )
            except Exception:
                continue

            if (
                inspected.get(
                    "classified_type"
                )
                == "html"
            ):
                continue

            asset = to_asset(
                policy=policy,
                parent_url=parent_url,
                child_url=(
                    inspected.get(
                        "final_url"
                    )
                    or url
                ),
                discovery_method=(
                    "iha_source_specific_mime"
                ),
                classified_type=(
                    inspected.get(
                        "classified_type"
                    )
                ),
                metadata={
                    "content_type":
                    inspected.get(
                        "content_type"
                    ),
                },
            )

            if asset is not None:
                output.append(
                    asset
                )

        return dedup_assets(
            output
        )

    @staticmethod
    def _is_meaningful_reference_url(url: str) -> bool:
        from urllib.parse import urlparse
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        path = parsed.path.lower()
        social = {
            "api.whatsapp.com", "wa.me",
            "facebook.com", "www.facebook.com",
            "linkedin.com", "www.linkedin.com",
            "twitter.com", "www.twitter.com",
            "x.com", "www.x.com",
            "bsky.app", "www.bsky.app",
        }
        if host in social:
            return False
        if path.endswith((".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif", ".avif")):
            return False
        return host in {"acrobat.adobe.com", "documentcloud.adobe.com"}

    def discover(
        self,
        *,
        policy,
        generic_discovery,
    ):
        output = []

        try:
            output.extend(
                generic_discovery.discover(
                    policy
                )
            )
        except Exception:
            pass

        resolver = PublicWorkflowResolver(
            extra_hosts={
                "cdn.prod.website-files.com",
                "assets-global.website-files.com",
                "acrobat.adobe.com",
                "documentcloud.adobe.com",
            }
        )

        diagnostics = []

        for page_url in self.DISCOVERY_PAGES:
            try:
                html, final_url = (
                    self._fetch_html(
                        page_url
                    )
                )
            except Exception as exc:
                diagnostics.append(
                    {
                        "page_url":
                        page_url,

                        "error":
                        str(exc),
                    }
                )

                continue

            resolution = (
                resolver.resolve_html_links(
                    policy=policy,
                    parent_url=final_url,
                    html=html,
                    workflow_type=(
                        "IHA_PUBLICATION_DOWNLOAD_WORKFLOW"
                    ),
                )
            )

            output.extend(
                resolution.assets
            )

            output.extend(
                item for item in resolution.references
                if self._is_meaningful_reference_url(item.child_url)
            )

            diagnostics.extend(
                resolution.diagnostics
            )

        seen = set()
        result = []

        for item in output:
            key = (
                item.child_url,
                item.status,
            )

            if key in seen:
                continue

            seen.add(
                key
            )

            item.metadata[
                "discovery_adapter"
            ] = self.name

            if diagnostics:
                item.metadata[
                    "workflow_diagnostics_count"
                ] = len(
                    diagnostics
                )

            result.append(
                item
            )

        return result
