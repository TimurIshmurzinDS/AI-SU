from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse

import httpx

from src.web_assets.discovery import (
    classify_mime,
    extension_from_url,
    filename_from_url,
    is_strict_data_asset,
)
from src.web_assets.models import DiscoveredAsset


URL_RE = re.compile(
    r"""https?://[^\s"'<>\\]+""",
    re.IGNORECASE,
)

SCRIPT_RE = re.compile(
    r"""<script[^>]+src=["']([^"']+)["']""",
    re.IGNORECASE,
)

HREF_RE = re.compile(
    r"""href=["']([^"']+)["']""",
    re.IGNORECASE,
)


@dataclass
class WorkflowResolution:
    assets: list[DiscoveredAsset] = field(
        default_factory=list
    )

    references: list[DiscoveredAsset] = field(
        default_factory=list
    )

    diagnostics: list[dict] = field(
        default_factory=list
    )


class PublicWorkflowResolver:
    """
    Resolve public download workflows conservatively.

    Allowed:
      - GET
      - HEAD
      - public redirects
      - parsing public HTML / JS text

    Not attempted:
      - authentication
      - CAPTCHA bypass
      - browser automation
      - private APIs
      - hidden POST submission
      - guessing/brute-forcing identifiers
    """

    def __init__(
        self,
        *,
        extra_hosts: set[str] | None = None,
    ):
        self.extra_hosts = {
            value.lower().rstrip(".")
            for value
            in (
                extra_hosts
                or set()
            )
        }

    @staticmethod
    def _client():
        return httpx.Client(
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
        )

    def _allowed_host(
        self,
        *,
        url: str,
        policy,
    ) -> bool:
        host = (
            urlparse(url).hostname
            or ""
        ).lower().rstrip(".")

        policy_hosts = {
            value.lower().rstrip(".")
            for value
            in policy.allowed_hosts
        }

        return (
            host in policy_hosts
            or host in self.extra_hosts
        )

    @staticmethod
    def _external_reference(
        *,
        policy,
        parent_url: str,
        child_url: str,
        reason: str,
        workflow_type: str,
        metadata: dict | None = None,
    ) -> DiscoveredAsset:
        return DiscoveredAsset(
            source_name=policy.source_name,
            parent_url=parent_url,
            child_url=child_url,
            anchor_text="",
            filename_hint=(
                filename_from_url(
                    child_url
                )
            ),
            extension=(
                extension_from_url(
                    child_url
                )
            ),
            classified_type=(
                "external_reference"
            ),
            allowed_host=True,
            allowed_type=False,
            discovered_at=(
                __import__(
                    "datetime"
                )
                .datetime
                .now(
                    __import__(
                        "datetime"
                    ).timezone.utc
                )
                .isoformat()
            ),
            status=(
                "REJECTED"
            ),
            metadata={
                "reference_status":
                "LINKED_EXTERNAL_REFERENCE",

                "reason":
                reason,

                "workflow_type":
                workflow_type,

                "downloadable":
                False,

                "requires_manual_or_future_resolver":
                True,

                **(
                    metadata
                    or {}
                ),
            },
        )

    @staticmethod
    def _strict_asset(
        *,
        policy,
        parent_url: str,
        child_url: str,
        classified_type: str | None,
        metadata: dict | None = None,
    ) -> DiscoveredAsset | None:
        if not is_strict_data_asset(
            url=child_url,
            classified_type=classified_type,
        ):
            return None

        return DiscoveredAsset(
            source_name=policy.source_name,
            parent_url=parent_url,
            child_url=child_url,
            anchor_text="",
            filename_hint=(
                filename_from_url(
                    child_url
                )
            ),
            extension=(
                extension_from_url(
                    child_url
                )
            ),
            classified_type=(
                classified_type
            ),
            allowed_host=True,
            allowed_type=True,
            discovered_at=(
                __import__(
                    "datetime"
                )
                .datetime
                .now(
                    __import__(
                        "datetime"
                    ).timezone.utc
                )
                .isoformat()
            ),
            status="DISCOVERED",
            metadata={
                "workflow_resolver":
                "public_get_head_v13_8b",

                **(
                    metadata
                    or {}
                ),
            },
        )

    def inspect_public_target(
        self,
        *,
        policy,
        parent_url: str,
        target_url: str,
        workflow_type: str,
    ) -> WorkflowResolution:
        result = WorkflowResolution()

        if not self._allowed_host(
            url=target_url,
            policy=policy,
        ):
            result.references.append(
                self._external_reference(
                    policy=policy,
                    parent_url=parent_url,
                    child_url=target_url,
                    reason=(
                        "EXTERNAL_HOST_NOT_APPROVED_FOR_DOWNLOAD"
                    ),
                    workflow_type=(
                        workflow_type
                    ),
                )
            )

            return result

        try:
            with self._client() as client:
                try:
                    response = client.head(
                        target_url
                    )

                    response.raise_for_status()

                except Exception:
                    response = client.get(
                        target_url
                    )

                    response.raise_for_status()

                final_url = str(
                    response.url
                )

                content_type = (
                    response.headers.get(
                        "content-type",
                        ""
                    )
                )

                classified = classify_mime(
                    content_type
                )

                result.diagnostics.append(
                    {
                        "target_url":
                        target_url,

                        "final_url":
                        final_url,

                        "content_type":
                        content_type,

                        "classified_type":
                        classified,
                    }
                )

                asset = self._strict_asset(
                    policy=policy,
                    parent_url=parent_url,
                    child_url=final_url,
                    classified_type=classified,
                    metadata={
                        "workflow_type":
                        workflow_type,

                        "content_type":
                        content_type,
                    },
                )

                if asset:
                    result.assets.append(
                        asset
                    )

                    return result

                if classified == "html":
                    result.references.append(
                        self._external_reference(
                            policy=policy,
                            parent_url=parent_url,
                            child_url=final_url,
                            reason=(
                                "PUBLIC_VIEWER_OR_FORM_NO_DIRECT_FILE"
                            ),
                            workflow_type=(
                                workflow_type
                            ),
                            metadata={
                                "content_type":
                                content_type,
                            },
                        )
                    )

                    return result

                result.references.append(
                    self._external_reference(
                        policy=policy,
                        parent_url=parent_url,
                        child_url=final_url,
                        reason=(
                            "PUBLIC_ENDPOINT_NOT_STRICT_DATA_ASSET"
                        ),
                        workflow_type=(
                            workflow_type
                        ),
                        metadata={
                            "content_type":
                            content_type,
                        },
                    )
                )

        except Exception as exc:
            result.references.append(
                self._external_reference(
                    policy=policy,
                    parent_url=parent_url,
                    child_url=target_url,
                    reason=(
                        "PUBLIC_WORKFLOW_REQUEST_FAILED"
                    ),
                    workflow_type=(
                        workflow_type
                    ),
                    metadata={
                        "error":
                        str(exc),
                    },
                )
            )

        return result

    def resolve_html_links(
        self,
        *,
        policy,
        parent_url: str,
        html: str,
        workflow_type: str,
    ) -> WorkflowResolution:
        result = WorkflowResolution()

        candidates = []

        candidates.extend(
            HREF_RE.findall(
                html
            )
        )

        candidates.extend(
            SCRIPT_RE.findall(
                html
            )
        )

        candidates.extend(
            URL_RE.findall(
                html
            )
        )

        seen = set()

        for raw in candidates:
            target = urljoin(
                parent_url,
                raw
            )

            if target in seen:
                continue

            seen.add(
                target
            )

            lower = target.casefold()

            relevant = (
                any(
                    ext in lower
                    for ext
                    in (
                        ".pdf",
                        ".csv",
                        ".tsv",
                        ".xlsx",
                        ".xls",
                        ".json",
                        ".xml",
                        ".geojson",
                        ".zip",
                        ".gpkg",
                        ".txt",
                    )
                )
                or "download" in lower
                or "export" in lower
                or "acrobat" in lower
                or "api." in lower
                or "gem-download-form" in lower
            )

            if not relevant:
                continue

            child = self.inspect_public_target(
                policy=policy,
                parent_url=parent_url,
                target_url=target,
                workflow_type=(
                    workflow_type
                ),
            )

            result.assets.extend(
                child.assets
            )

            result.references.extend(
                child.references
            )

            result.diagnostics.extend(
                child.diagnostics
            )

        return self._dedup(
            result
        )

    @staticmethod
    def _dedup(
        result: WorkflowResolution,
    ) -> WorkflowResolution:
        asset_seen = set()
        ref_seen = set()

        assets = []
        refs = []

        for item in result.assets:
            if item.child_url in asset_seen:
                continue

            asset_seen.add(
                item.child_url
            )

            assets.append(
                item
            )

        for item in result.references:
            if (
                item.child_url
                in asset_seen
                or item.child_url
                in ref_seen
            ):
                continue

            ref_seen.add(
                item.child_url
            )

            refs.append(
                item
            )

        result.assets = assets
        result.references = refs

        return result
