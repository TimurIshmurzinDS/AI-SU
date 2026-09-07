from __future__ import annotations

from pathlib import Path

from src.graph.config import (
    GraphDBConfig,
)


class GraphDBClient:
    def __init__(
        self,
        config: GraphDBConfig | None = None,
    ):
        self.config = (
            config
            or GraphDBConfig.from_env()
        )

    def _requests(
        self,
    ):
        try:
            import requests
        except ImportError as exc:
            raise RuntimeError(
                "GraphDB HTTP dependency is not installed. "
                "Run: pip install -r requirements-graph.txt"
            ) from exc

        return requests

    def list_repositories(
        self,
    ) -> list[dict]:
        requests = self._requests()

        response = requests.get(
            (
                f"{self.config.base_url}"
                "/rest/repositories"
            ),
            headers={
                "Accept":
                "application/json",
            },
            timeout=(
                self.config
                .timeout_seconds
            ),
        )

        response.raise_for_status()

        payload = response.json()

        if not isinstance(
            payload,
            list,
        ):
            raise RuntimeError(
                "Unexpected GraphDB repository response."
            )

        return payload

    def repository_exists(
        self,
    ) -> bool:
        return any(
            item.get("id")
            == self.config.repository_id
            for item
            in self.list_repositories()
        )

    def create_repository(
        self,
        *,
        config_ttl: str,
    ) -> bool:
        if self.repository_exists():
            return False

        requests = self._requests()

        response = requests.post(
            (
                f"{self.config.base_url}"
                "/rest/repositories"
            ),
            files={
                "config": (
                    (
                        self.config
                        .repository_id
                        + "-config.ttl"
                    ),
                    config_ttl.encode(
                        "utf-8"
                    ),
                    "text/turtle",
                )
            },
            timeout=(
                self.config
                .timeout_seconds
            ),
        )

        if response.status_code not in {
            200,
            201,
            204,
        }:
            raise RuntimeError(
                "GraphDB repository creation failed: "
                f"HTTP {response.status_code} "
                f"{response.text[:500]}"
            )

        return True

    def repository_size(
        self,
    ) -> int:
        requests = self._requests()

        # Repository endpoint itself is portable and avoids dependence on
        # management REST response formats.
        payload = self.select(
            """
SELECT (COUNT(*) AS ?count)
WHERE {
    ?s ?p ?o
}
"""
        )

        bindings = (
            payload
            .get(
                "results",
                {},
            )
            .get(
                "bindings",
                [],
            )
        )

        if not bindings:
            return 0

        try:
            return int(
                bindings[0][
                    "count"
                ][
                    "value"
                ]
            )
        except (
            KeyError,
            TypeError,
            ValueError,
        ) as exc:
            raise RuntimeError(
                "Unexpected GraphDB size response."
            ) from exc

    def replace_named_graph(
        self,
        *,
        graph_iri: str,
        ntriples_path: str | Path,
    ):
        requests = self._requests()

        path = Path(
            ntriples_path
        )

        if not path.exists():
            raise RuntimeError(
                f"Graph export not found: {path}"
            )

        context_value = (
            f"<{graph_iri}>"
        )

        delete_response = (
            requests.delete(
                self.config
                .statements_url,
                params={
                    "context":
                    context_value,
                },
                timeout=(
                    self.config
                    .timeout_seconds
                ),
            )
        )

        if (
            delete_response
            .status_code
            not in {
                200,
                202,
                204,
            }
        ):
            raise RuntimeError(
                "Could not clear named graph "
                f"{graph_iri}: "
                f"HTTP "
                f"{delete_response.status_code} "
                f"{delete_response.text[:500]}"
            )

        data = path.read_bytes()

        if not data:
            return {
                "graph":
                graph_iri,
                "bytes":
                0,
                "status":
                "empty",
            }

        response = requests.post(
            self.config
            .statements_url,
            params={
                "context":
                context_value,
            },
            headers={
                "Content-Type":
                "application/n-triples",
            },
            data=data,
            timeout=max(
                30,
                self.config
                .timeout_seconds,
            ),
        )

        if response.status_code not in {
            200,
            201,
            202,
            204,
        }:
            raise RuntimeError(
                "GraphDB RDF load failed for "
                f"{graph_iri}: "
                f"HTTP {response.status_code} "
                f"{response.text[:500]}"
            )

        return {
            "graph":
            graph_iri,
            "bytes":
            len(data),
            "status":
            "loaded",
        }

    def select(
        self,
        query: str,
    ) -> dict:
        requests = self._requests()

        response = requests.post(
            self.config
            .repository_url,
            data={
                "query":
                query,
            },
            headers={
                "Accept":
                "application/sparql-results+json",
            },
            timeout=(
                self.config
                .timeout_seconds
            ),
        )

        if response.status_code != 200:
            raise RuntimeError(
                "GraphDB SPARQL query failed: "
                f"HTTP {response.status_code} "
                f"{response.text[:1000]}"
            )

        return response.json()
