from __future__ import annotations

import httpx

from src.web_assets.source_adapters.base import (
    SourceSpecificDiscoveryAdapter,
)
from src.web_assets.source_adapters.workflow import (
    PublicWorkflowResolver,
)


class GEMHydropowerDiscoveryAdapter(
    SourceSpecificDiscoveryAdapter
):
    name = "gem_hydropower_v13_8b"

    SOURCE_NAME = "gem-hydropower"

    DISCOVERY_PAGES = (
        "https://globalenergymonitor.org/projects/global-hydropower-tracker",
        "https://globalenergymonitor.org/download-data",
        "https://globalenergymonitor.org/download-experiments",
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

        Direct strict data/document URLs are returned immediately.
        Extension-less public endpoints may be classified through
        the supplied inspector callback.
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
            "globalenergymonitor.org",
            "www.globalenergymonitor.org",
            "docs.google.com",
            "drive.google.com",
            "storage.googleapis.com",
            "api.globalenergymonitor.org",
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
                raw
            ):
                continue

            direct = to_asset(
                policy=policy,
                parent_url=parent_url,
                child_url=url,
                discovery_method=(
                    "gem_source_specific_direct"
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
                    "gem_source_specific_mime"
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
        fragment = parsed.fragment.lower()
        if fragment in {"top", "main-content"}:
            return False
        social = {
            "facebook.com", "www.facebook.com",
            "linkedin.com", "www.linkedin.com",
            "twitter.com", "www.twitter.com",
            "x.com", "www.x.com",
            "bsky.app", "www.bsky.app",
            "api.whatsapp.com", "wa.me",
        }
        if host in social:
            return False
        if path.endswith((".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif", ".avif")):
            return False
        filename = path.rsplit("/", 1)[-1]
        if filename in {"tool-analytics.js", "gem-download-form.bundle.js", "gem-download-page.js"}:
            return False
        return host == "api.globalenergymonitor.org" and path.rstrip("/") == "/download"

    def classify_gated_forms(self, *, html: str, parent_url: str, policy):
        from html.parser import HTMLParser
        from src.web_assets.source_adapters.workflow import PublicWorkflowResolver

        class FormParser(HTMLParser):
            def __init__(self):
                super().__init__()
                self.forms = []
            def handle_starttag(self, tag, attrs):
                if tag.lower() != "gem-download-form":
                    return
                self.forms.append({k.lower(): v for k, v in attrs if k})

        parser = FormParser()
        parser.feed(html)
        refs = []
        for attrs in parser.forms:
            raw_slugs = attrs.get("slugs") or ""
            slugs = [x.strip() for x in raw_slugs.split(",") if x.strip()]
            if "hydropower-tracker" not in slugs:
                continue
            ref = PublicWorkflowResolver._external_reference(
                policy=policy,
                parent_url=parent_url,
                child_url=parent_url.split("#", 1)[0] + "#download",
                reason="USER_GATED_DOWNLOAD_WORKFLOW",
                workflow_type="GEM_CAPABILITY_TOKEN_DOWNLOAD",
                metadata={
                    "reference_status": "USER_GATED_DOWNLOAD_WORKFLOW",
                    "workflow_provider": "Global Energy Monitor",
                    "form_title": attrs.get("title") or "",
                    "requested_slugs": slugs,
                    "requires_user_submission": True,
                    "requires_contact_information": True,
                    "requires_use_case": True,
                    "requires_license_acceptance": True,
                    "requires_capability_token": True,
                    "automated_submission_allowed": False,
                    "downloadable": False,
                    "workflow_component": "gem-download-form",
                },
            )
            ref.metadata["reference_status"] = "USER_GATED_DOWNLOAD_WORKFLOW"
            refs.append(ref)
        return refs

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
                "api.globalenergymonitor.org",
                "docs.google.com",
                "drive.google.com",
                "storage.googleapis.com",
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

            gated_refs = self.classify_gated_forms(
                html=html,
                parent_url=final_url,
                policy=policy,
            )
            output.extend(gated_refs)

            resolution = (
                resolver.resolve_html_links(
                    policy=policy,
                    parent_url=final_url,
                    html=html,
                    workflow_type=(
                        "GEM_PUBLIC_DOWNLOAD_WORKFLOW"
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
