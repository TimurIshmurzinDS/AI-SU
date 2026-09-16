from __future__ import annotations

import json
from pathlib import Path

from src.web_pipeline.global_entities import (
    WebGlobalEntityResolver,
    normalize_exact,
)
from src.web_pipeline.service import (
    WebCanonicalPipelineService,
)
from src.web_semantics.service import (
    WebSemanticPreviewService,
)


class WebGlobalEntityIntegrationService:
    def __init__(
        self,
    ):
        self.preview_service = (
            WebSemanticPreviewService()
        )

        self.web_pipeline = (
            WebCanonicalPipelineService()
        )

        self.entity_resolver = (
            WebGlobalEntityResolver()
        )

    def resolve(
        self,
        source_name: str,
        *,
        apply: bool = False,
        offline: bool = False,
    ):
        (
            _adapter,
            preview,
            _preview_path,
        ) = self.preview_service.preview(
            source_name, offline=offline
        )

        resolutions = (
            self.entity_resolver
            .resolve_apply(
                preview
            )
            if apply
            else self.entity_resolver
            .resolve_preview(
                preview
            )
        )

        resolution_map = (
            self.entity_resolver
            .resolution_map(
                resolutions
            )
        )

        run, _run_path = (
            self.web_pipeline.run(
                source_name, offline=offline
            )
        )

        projected_facts = []

        for fact in (
            run.canonical_facts
        ):
            key = (
                normalize_exact(
                    fact.subject_type
                ),
                normalize_exact(
                    fact.subject_name
                ),
            )

            resolution = (
                resolution_map.get(
                    key
                )
            )

            if not resolution:
                continue

            payload = (
                fact.model_dump(
                    mode="json"
                )
            )

            payload[
                "global_entity_id"
            ] = (
                resolution.entity_id
            )

            payload[
                "entity_resolution_status"
            ] = (
                resolution.status
            )

            payload[
                "resolved_canonical_name"
            ] = (
                resolution.resolved_name
            )

            projected_facts.append(
                payload
            )

        output = {
            "source_name":
            source_name,

            "apply":
            apply,

            "entities":
            [
                {
                    "entity_type":
                    item.entity_type,

                    "requested_name":
                    item.requested_name,

                    "resolved_name":
                    item.resolved_name,

                    "entity_id":
                    item.entity_id,

                    "status":
                    item.status,

                    "matched_by":
                    item.matched_by,

                    "aliases":
                    item.aliases,

                    "source_name":
                    item.source_name,

                    "source_url":
                    item.source_url,
                }
                for item
                in resolutions
            ],

            "canonical_facts":
            projected_facts,
        }

        target_dir = (
            Path(
                "storage/web_pipeline/global_entities"
            )
            / source_name
        )

        target_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        path = (
            target_dir
            / (
                "applied.json"
                if apply
                else "preview.json"
            )
        )

        path.write_text(
            json.dumps(
                output,
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        return (
            output,
            path,
        )
