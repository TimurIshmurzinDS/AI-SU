from __future__ import annotations

from typing import Any

from .client import GraphDBClient


class GraphReader:
    def __init__(
        self,
        client: GraphDBClient,
    ):
        self.client = client

    @staticmethod
    def _value(
        binding: dict[str, Any],
        key: str,
    ) -> str | None:
        item = binding.get(key)

        if not item:
            return None

        return item.get("value")

    @staticmethod
    def _escape_literal(
        value: str,
    ) -> str:
        return (
            value
            .replace("\\", "\\\\")
            .replace('"', '\\"')
        )

    def entity_exists(
        self,
        uri: str,
    ) -> bool:
        query = f"""
        ASK {{
            <{uri}> ?p ?o .
        }}
        """

        return self.client.ask(query)

    def find_by_local_name(
        self,
        local_name: str,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        escaped = self._escape_literal(
            local_name
        )

        query = f"""
        PREFIX rdfs:
            <http://www.w3.org/2000/01/rdf-schema#>

        SELECT DISTINCT
            ?entity
            ?label
            ?type
        WHERE {{
            ?entity ?p ?o .

            BIND(
                REPLACE(
                    STR(?entity),
                    "^.*[#/]",
                    ""
                )
                AS ?localName
            )

            FILTER(
                LCASE(?localName)
                =
                LCASE("{escaped}")
            )

            OPTIONAL {{
                ?entity rdfs:label ?label .
            }}

            OPTIONAL {{
                ?entity a ?type .
            }}
        }}
        LIMIT {limit}
        """

        rows = self.client.query(query)

        result = []

        for row in rows:
            result.append(
                {
                    "uri":
                        self._value(
                            row,
                            "entity",
                        ),

                    "label":
                        self._value(
                            row,
                            "label",
                        ),

                    "type":
                        self._value(
                            row,
                            "type",
                        ),
                }
            )

        return result

    def find_by_exact_label(
        self,
        label: str,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        escaped = self._escape_literal(
            label
        )

        query = f"""
        PREFIX rdfs:
            <http://www.w3.org/2000/01/rdf-schema#>

        SELECT DISTINCT
            ?entity
            ?label
            ?type
        WHERE {{
            ?entity rdfs:label ?label .

            FILTER(
                LCASE(STR(?label))
                =
                LCASE("{escaped}")
            )

            OPTIONAL {{
                ?entity a ?type .
            }}
        }}
        LIMIT {limit}
        """

        rows = self.client.query(query)

        result = []

        for row in rows:
            result.append(
                {
                    "uri":
                        self._value(
                            row,
                            "entity",
                        ),

                    "label":
                        self._value(
                            row,
                            "label",
                        ),

                    "type":
                        self._value(
                            row,
                            "type",
                        ),
                }
            )

        return result

    def find_by_label_contains(
        self,
        label: str,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        escaped = self._escape_literal(
            label
        )

        query = f"""
        PREFIX rdfs:
            <http://www.w3.org/2000/01/rdf-schema#>

        SELECT DISTINCT
            ?entity
            ?label
            ?type
        WHERE {{
            ?entity rdfs:label ?label .

            FILTER(
                CONTAINS(
                    LCASE(STR(?label)),
                    LCASE("{escaped}")
                )
            )

            OPTIONAL {{
                ?entity a ?type .
            }}
        }}
        LIMIT {limit}
        """

        rows = self.client.query(query)

        result = []

        for row in rows:
            result.append(
                {
                    "uri":
                        self._value(
                            row,
                            "entity",
                        ),

                    "label":
                        self._value(
                            row,
                            "label",
                        ),

                    "type":
                        self._value(
                            row,
                            "type",
                        ),
                }
            )

        return result

    def predicate_exists(
        self,
        uri: str,
    ) -> bool:
        query = f"""
        ASK {{
            ?s <{uri}> ?o .
        }}
        """

        return self.client.ask(query)

    def class_exists(
        self,
        uri: str,
    ) -> bool:
        query = f"""
        ASK {{
            ?s a <{uri}> .
        }}
        """

        return self.client.ask(query)
