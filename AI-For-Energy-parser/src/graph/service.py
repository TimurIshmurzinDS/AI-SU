from __future__ import annotations

from src.graph.client import (
    GraphDBClient,
)
from src.graph.config import (
    GraphDBConfig,
)
from src.graph.projector import (
    GraphProjector,
)
from src.graph.repository import (
    repository_config_ttl,
)
from src.graph import vocab


class GraphService:
    def __init__(
        self,
        config: GraphDBConfig | None = None,
    ):
        self.config = (
            config
            or GraphDBConfig.from_env()
        )

        self.client = (
            GraphDBClient(
                self.config
            )
        )

    def build(
        self,
    ):
        # V10_2_REGISTRY_METRICS_IN_MAIN_GRAPH_PIPELINE
        #
        # GraphProjector writes the deterministic canonical base graph.
        # Registry workforce/job metrics are an additional deterministic
        # projection over the same exported files. They MUST be applied here,
        # because GraphService.load() calls self.build() before loading and
        # therefore used to overwrite the augmented files with the base graph.
        from dataclasses import replace

        from src.graph.hydro_registry_metrics_projection import (
            augment as augment_registry_metrics,
        )

        projection = (
            GraphProjector()
            .build()
        )

        metrics = (
            augment_registry_metrics()
        )

        return replace(
            projection,
            semantic_triples=int(
                metrics.get(
                    "semantic_triples_after",
                    projection.semantic_triples,
                )
            ),
            provenance_triples=int(
                metrics.get(
                    "provenance_triples_after",
                    projection.provenance_triples,
                )
            ),
        )

    def doctor(
        self,
    ) -> dict:
        result = {
            "ready":
            False,

            "base_url":
            self.config.base_url,

            "repository":
            self.config.repository_id,

            "repository_exists":
            False,

            "triples":
            None,

            "warning":
            "",
        }

        try:
            repositories = (
                self.client
                .list_repositories()
            )

            exists = any(
                item.get("id")
                == self.config
                .repository_id
                for item
                in repositories
            )

            result[
                "repository_exists"
            ] = exists

            if exists:
                result[
                    "triples"
                ] = (
                    self.client
                    .repository_size()
                )

            result[
                "ready"
            ] = exists

        except Exception as exc:
            result[
                "warning"
            ] = str(exc)

        return result

    def init_repository(
        self,
    ) -> dict:
        created = (
            self.client
            .create_repository(
                config_ttl=(
                    repository_config_ttl(
                        self.config
                    )
                )
            )
        )

        return {
            "created":
            created,

            "repository":
            self.config
            .repository_id,

            "base_url":
            self.config
            .base_url,
        }

    def load(
        self,
    ) -> dict:
        projection = self.build()

        if (
            not self.client
            .repository_exists()
        ):
            raise RuntimeError(
                "GraphDB repository does not exist. "
                "Run: python -m src.cli graph-init"
            )

        semantic = (
            self.client
            .replace_named_graph(
                graph_iri=(
                    self.config
                    .semantic_graph_iri
                ),
                ntriples_path=(
                    projection
                    .semantic_path
                ),
            )
        )

        provenance = (
            self.client
            .replace_named_graph(
                graph_iri=(
                    self.config
                    .provenance_graph_iri
                ),
                ntriples_path=(
                    projection
                    .provenance_path
                ),
            )
        )

        return {
            "entities":
            projection.entities,

            "relations":
            projection.relations,

            "assertions":
            projection.assertions,

            "semantic_triples":
            projection.semantic_triples,

            "provenance_triples":
            projection.provenance_triples,

            "semantic_load":
            semantic,

            "provenance_load":
            provenance,
        }

    def stats(
        self,
    ) -> dict:
        query = f"""
SELECT
    (COUNT(DISTINCT ?entity) AS ?entities)
    (COUNT(DISTINCT ?relation) AS ?relations)
    (COUNT(DISTINCT ?assertion) AS ?assertions)
WHERE {{
    OPTIONAL {{
        ?entity a <{vocab.CANONICAL_ENTITY}> .
    }}
    OPTIONAL {{
        ?relation a <{vocab.CANONICAL_RELATION}> .
    }}
    OPTIONAL {{
        ?assertion a <{vocab.CANONICAL_ASSERTION}> .
    }}
}}
"""

        payload = (
            self.client
            .select(
                query
            )
        )

        bindings = (
            payload.get(
                "results",
                {},
            )
            .get(
                "bindings",
                [],
            )
        )

        result = {
            "repository":
            self.config.repository_id,

            "repository_triples":
            self.client.repository_size(),

            "entities":
            0,

            "relations":
            0,

            "assertions":
            0,
        }

        if bindings:
            row = bindings[0]

            for key in [
                "entities",
                "relations",
                "assertions",
            ]:
                try:
                    result[key] = int(
                        row[
                            key
                        ][
                            "value"
                        ]
                    )
                except (
                    KeyError,
                    TypeError,
                    ValueError,
                ):
                    pass

        return result

    def sample_edges(
        self,
        *,
        limit: int = 50,
    ) -> list[dict]:
        predicates = " ".join(
            f"<{iri}>"
            for iri
            in vocab
            .PREDICATE_BY_NAME
            .values()
        )

        query = f"""
SELECT ?subject ?subjectLabel ?predicate ?object ?objectLabel
WHERE {{
    VALUES ?predicate {{
        {predicates}
    }}

    ?subject ?predicate ?object .

    OPTIONAL {{
        ?subject <{vocab.LABEL}> ?subjectLabel .
    }}

    OPTIONAL {{
        ?object <{vocab.LABEL}> ?objectLabel .
    }}
}}
ORDER BY ?subjectLabel ?predicate ?objectLabel
LIMIT {int(limit)}
"""

        payload = (
            self.client
            .select(
                query
            )
        )

        rows = []

        for binding in (
            payload.get(
                "results",
                {},
            )
            .get(
                "bindings",
                [],
            )
        ):
            rows.append(
                {
                    key:
                    value.get(
                        "value"
                    )
                    for key, value
                    in binding.items()
                }
            )

        return rows
