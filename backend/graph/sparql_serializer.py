from __future__ import annotations

import json
from typing import Any

from backend.ingestion.semantic.graph_proposal import (
    GraphChangeProposal,
    RDFLiteral,
)


class SPARQLSerializer:
    """
    Converts GraphChangeProposal into SPARQL.

    No network access here.
    Pure serialization only.
    """

    @staticmethod
    def _escape_uri(uri: str) -> str:
        return (
            uri
            .replace(">", "%3E")
            .replace("<", "%3C")
        )

    @staticmethod
    def _literal(
        literal: RDFLiteral,
    ) -> str:

        value: Any = literal.value

        # Always serialize lexical form safely.
        lexical = json.dumps(
            str(value),
            ensure_ascii=False,
        )

        if literal.language:
            return (
                f"{lexical}"
                f"@{literal.language}"
            )

        if literal.datatype_uri:
            return (
                f"{lexical}^^"
                f"<{literal.datatype_uri}>"
            )

        return lexical

    def triple_line(
        self,
        triple,
    ) -> str:

        subject = (
            f"<{self._escape_uri(triple.subject)}>"
        )

        predicate = (
            f"<{self._escape_uri(triple.predicate)}>"
        )

        if triple.object_uri is not None:
            obj = (
                f"<{self._escape_uri(triple.object_uri)}>"
            )

        elif triple.object_literal is not None:
            obj = self._literal(
                triple.object_literal
            )

        else:
            raise ValueError(
                "RDF triple proposal has neither "
                "object_uri nor object_literal"
            )

        return (
            f"{subject} "
            f"{predicate} "
            f"{obj} ."
        )

    def serialize_triples(
        self,
        proposal: GraphChangeProposal,
    ) -> list[str]:

        return [
            self.triple_line(triple)
            for triple in proposal.triples
        ]

    def insert_data(
        self,
        *,
        proposal: GraphChangeProposal,
        graph_uri: str | None = None,
    ) -> str:

        lines = self.serialize_triples(
            proposal
        )

        if not lines:
            return ""

        body = "\n".join(
            f"    {line}"
            for line in lines
        )

        if graph_uri:
            return (
                "INSERT DATA {\n"
                f"  GRAPH <{graph_uri}> {{\n"
                f"{body}\n"
                "  }\n"
                "}"
            )

        return (
            "INSERT DATA {\n"
            f"{body}\n"
            "}"
        )

    @staticmethod
    def clear_graph(
        graph_uri: str,
    ) -> str:
        return (
            f"CLEAR GRAPH <{graph_uri}>"
        )

    @staticmethod
    def drop_graph(
        graph_uri: str,
    ) -> str:
        return (
            f"DROP SILENT GRAPH <{graph_uri}>"
        )

    @staticmethod
    def ask_graph_exists(
        graph_uri: str,
    ) -> str:
        return f"""
        ASK {{
            GRAPH <{graph_uri}> {{
                ?s ?p ?o .
            }}
        }}
        """

    @staticmethod
    def count_graph_triples(
        graph_uri: str,
    ) -> str:
        return f"""
        SELECT
            (COUNT(*) AS ?count)
        WHERE {{
            GRAPH <{graph_uri}> {{
                ?s ?p ?o .
            }}
        }}
        """
