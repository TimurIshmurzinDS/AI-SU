from __future__ import annotations

from urllib.parse import (
    quote,
    urlsplit,
)


class MediaWikiConnector:
    """
    Small MediaWiki utility used by source adapters.

    V13 crawling still works through normal HTML, but this exposes deterministic
    MediaWiki API candidates for future deep wiki enumeration without leaking
    MediaWiki-specific logic into UniversalWebCrawler.
    """

    name = "mediawiki"

    @staticmethod
    def api_candidates(
        page_url: str,
    ) -> list[str]:
        parts = urlsplit(
            page_url
        )

        root = (
            f"{parts.scheme}://"
            f"{parts.netloc}"
        )

        return [
            root + "/api.php",
            root + "/w/api.php",
        ]

    @staticmethod
    def query_url(
        api_url: str,
        *,
        page_title: str,
    ) -> str:
        return (
            f"{api_url}"
            "?action=parse"
            "&format=json"
            "&prop=links|externallinks|images"
            "&page="
            + quote(
                page_title
            )
        )
