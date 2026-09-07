from __future__ import annotations

import json
from pathlib import Path

from src.web_pipeline.global_service import (
    WebGlobalEntityIntegrationService,
)
from src.web_projection.dwh import (
    WebDWHProjector,
)
from src.web_projection.graph import (
    WebGraphProjector,
)


DEFAULT_SOURCES = [
    "kegoc",
    "gem-hydropower",
    "iha-outlook-2025",
]


class WebProjectionService:
    def __init__(
        self,
    ):
        self.global_service = (
            WebGlobalEntityIntegrationService()
        )

        self.dwh = (
            WebDWHProjector()
        )

        self.graph = (
            WebGraphProjector()
        )

    def collect(
        self,
    ):
        facts = []
        entities = {}

        for source in DEFAULT_SOURCES:
            output, _path = (
                self.global_service
                .resolve(
                    source,
                    apply=False,
                )
            )

            for fact in output[
                "canonical_facts"
            ]:
                facts.append(
                    fact
                )

            for entity in output[
                "entities"
            ]:
                entities[
                    entity[
                        "entity_id"
                    ]
                ] = entity

        return (
            facts,
            list(
                entities.values()
            ),
        )

    def run(
        self,
        *,
        apply: bool,
    ):
        facts, entities = (
            self.collect()
        )

        before = (
            self.dwh.counts()
        )

        dwh_summary, skipped = (
            self.dwh.project(
                facts=facts,
                apply=apply,
            )
        )

        graph_result = (
            self.graph.apply(
                entities=entities,
                apply=apply,
            )
        )

        after = (
            self.dwh.counts()
        )

        try:
            graph_triples = (
                self.graph
                .count_graph_triples()
            )
        except Exception:
            graph_triples = None

        result = {
            "mode":
            (
                "APPLY"
                if apply
                else "DRY_RUN"
            ),

            "dwh_before":
            before,

            "dwh_after":
            after,

            "dwh":
            dwh_summary.__dict__,

            "skipped":
            skipped,

            "graph":
            {
                **graph_result,

                "repository_graph_triples":
                graph_triples,
            },

            "safety":
            {
                "existing_observations_deleted":
                0,

                "existing_graphs_cleared":
                False,

                "web_named_graph_only":
                True,
            },
        }

        target = Path(
            "storage/web_projection/"
            + (
                "apply.json"
                if apply
                else "dry_run.json"
            )
        )

        target.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        target.write_text(
            json.dumps(
                result,
                ensure_ascii=False,
                indent=2,
                default=str,
            ),
            encoding="utf-8",
        )

        return (
            result,
            target,
        )
