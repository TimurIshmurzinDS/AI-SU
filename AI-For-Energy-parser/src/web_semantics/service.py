from __future__ import annotations

import httpx

from src.sources.connectors.web_registry import WebConnectorRegistry
from src.web_semantics.registry import WebSemanticAdapterRegistry
from src.web_semantics.consistency import ensure_fact_subject_entities, unresolved_fact_subjects
from src.web_semantics.store import WebSemanticPreviewStore
from src.web_semantics.text import html_to_normalized_text


class WebSemanticPreviewService:
    def __init__(
        self,
    ):
        self.sources = (
            WebConnectorRegistry()
        )

        self.adapters = (
            WebSemanticAdapterRegistry()
        )

        self.store = (
            WebSemanticPreviewStore()
        )

    def preview(
        self,
        source_name: str,
        *,
        timeout_seconds: float = 30.0,
        offline: bool = False,
    ):
        if offline:
            cached = self.store.load_latest(source_name)
            adapter = self.adapters.find(source_name=source_name, url=cached.source_url)
            return adapter, cached, None
        profile = (
            self.sources.get(
                source_name
            )
        )

        url = (
            profile.seed_urls[
                0
            ]
        )

        with httpx.Client(
            follow_redirects=True,
            timeout=timeout_seconds,
            headers={
                "User-Agent":
                (
                    "HydroDataPlatform/0.13 "
                    "(semantic adapter preview)"
                )
            },
        ) as client:
            response = client.get(
                url
            )

            response.raise_for_status()

        final_url = str(
            response.url
        )

        title, text = (
            html_to_normalized_text(
                response.text
            )
        )

        adapter = (
            self.adapters.find(
                source_name=source_name,
                url=final_url,
            )
        )

        preview = adapter.extract(
            source_name=source_name,
            url=final_url,
            title=title,
            text=text,
        )

        ensure_fact_subject_entities(
            preview
        )

        missing = unresolved_fact_subjects(
            preview
        )

        if missing:
            preview.warnings.append(
                "Unresolved fact subjects: "
                + ", ".join(
                    f"{entity_type}:{name}"
                    for entity_type, name
                    in missing
                )
            )

        path = self.store.save(
            preview
        )

        return (
            adapter,
            preview,
            path,
        )
