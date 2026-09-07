from __future__ import annotations

import json
import re
from typing import Any

from .client import GraphDBClient
from .sparql_serializer import (
    SPARQLSerializer,
)

from backend.ingestion.semantic.graph_proposal import (
    GraphChangeProposal,
)


AE_ONTOLOGY = (
    "http://ai-energy.kz/ontology/"
)

AE_RESOURCE = (
    "http://ai-energy.kz/resource/"
)


class GraphWriter:
    def __init__(
        self,
        client: GraphDBClient,
    ):
        self.client = client
        self.serializer = (
            SPARQLSerializer()
        )

    # ========================================================
    # Legacy methods
    # ========================================================

    @staticmethod
    def slugify(
        value: str,
    ) -> str:
        value = value.strip().lower()

        value = re.sub(
            r"[^a-zA-Z0-9_-]+",
            "-",
            value,
        )

        value = re.sub(
            r"-+",
            "-",
            value,
        )

        return (
            value.strip("-")
            or "entity"
        )

    def build_resource_uri(
        self,
        entity_type: str,
        identifier: str,
    ) -> str:
        return (
            f"{AE_RESOURCE}"
            f"{self.slugify(entity_type)}/"
            f"{self.slugify(identifier)}"
        )

    @staticmethod
    def literal(
        value: Any,
    ) -> str:
        if isinstance(
            value,
            bool,
        ):
            return (
                '"true"^^'
                '<http://www.w3.org/2001/XMLSchema#boolean>'
                if value
                else
                '"false"^^'
                '<http://www.w3.org/2001/XMLSchema#boolean>'
            )

        if isinstance(
            value,
            int,
        ):
            return (
                f'"{value}"^^'
                '<http://www.w3.org/2001/XMLSchema#integer>'
            )

        if isinstance(
            value,
            float,
        ):
            return (
                f'"{value}"^^'
                '<http://www.w3.org/2001/XMLSchema#double>'
            )

        escaped = json.dumps(
            str(value),
            ensure_ascii=False,
        )

        return escaped

    def insert_triples(
        self,
        triples: list[
            tuple[
                str,
                str,
                str,
                bool,
            ]
        ],
    ) -> None:

        lines = []

        for (
            subject,
            predicate,
            obj,
            object_is_uri,
        ) in triples:

            if object_is_uri:
                object_text = (
                    f"<{obj}>"
                )
            else:
                object_text = (
                    self.literal(obj)
                )

            lines.append(
                f"<{subject}> "
                f"<{predicate}> "
                f"{object_text} ."
            )

        if not lines:
            return

        sparql = (
            "INSERT DATA {\n"
            + "\n".join(lines)
            + "\n}"
        )

        self.client.update(
            sparql
        )

    # ========================================================
    # New proposal-based API
    # ========================================================

    def preview_proposal(
        self,
        *,
        proposal: GraphChangeProposal,
        graph_uri: str | None = None,
    ) -> str:
        """
        Build SPARQL but do not execute it.
        """

        return (
            self.serializer.insert_data(
                proposal=proposal,
                graph_uri=graph_uri,
            )
        )

    def commit_proposal(
        self,
        *,
        proposal: GraphChangeProposal,
        graph_uri: str,
    ) -> str:
        """
        Write proposal into a named graph.

        Returns executed SPARQL for logging/debugging.
        """

        sparql = (
            self.preview_proposal(
                proposal=proposal,
                graph_uri=graph_uri,
            )
        )

        if not sparql:
            return ""

        self.client.update(
            sparql
        )

        return sparql

    def graph_exists(
        self,
        graph_uri: str,
    ) -> bool:

        query = (
            self.serializer
            .ask_graph_exists(
                graph_uri
            )
        )

        return self.client.ask(
            query
        )

    def count_graph_triples(
        self,
        graph_uri: str,
    ) -> int:

        query = (
            self.serializer
            .count_graph_triples(
                graph_uri
            )
        )

        rows = self.client.query(
            query
        )

        if not rows:
            return 0

        value = (
            rows[0]
            .get("count", {})
            .get("value")
        )

        if value is None:
            return 0

        return int(value)

    def rollback_graph(
        self,
        graph_uri: str,
    ) -> None:
        """
        Completely remove a named ingestion graph.
        """

        sparql = (
            self.serializer
            .drop_graph(
                graph_uri
            )
        )

        self.client.update(
            sparql
        )
