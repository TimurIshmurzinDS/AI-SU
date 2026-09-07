from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import quote

import httpx


WEB_GRAPH = (
    "https://aiforenergy.kz/graph/web-semantic"
)

BASE_IRI = (
    "https://aiforenergy.kz/resource/"
)


TYPE_IRIS = {
    "electricity_system":
    "https://aiforenergy.kz/ontology/ElectricitySystem",

    "hydropower_plant":
    "https://aiforenergy.kz/ontology/HydropowerPlant",

    "dataset":
    "https://aiforenergy.kz/ontology/Dataset",

    "global_hydropower_sector":
    "https://aiforenergy.kz/ontology/HydropowerSector",

    "region":
    "https://aiforenergy.kz/ontology/Region",
}


def _iri_escape(value: str) -> str:
    return quote(
        value,
        safe="",
    )


def _literal(value: str) -> str:
    return (
        value
        .replace(
            "\\",
            "\\\\",
        )
        .replace(
            '"',
            '\\"',
        )
        .replace(
            "\n",
            "\\n",
        )
        .replace(
            "\r",
            "\\r",
        )
    )


class WebGraphProjector:
    def __init__(
        self,
        *,
        base_url: str | None = None,
        repository: str | None = None,
    ):
        self.base_url = (
            base_url
            or os.getenv(
                "GRAPHDB_URL"
            )
            or "http://localhost:7201"
        ).rstrip(
            "/"
        )

        self.repository = (
            repository
            or os.getenv(
                "GRAPHDB_REPOSITORY"
            )
            or "hydro-kg"
        )

    def build_ntriples(
        self,
        entities: list[dict],
    ) -> str:
        lines = []

        seen = set()

        for entity in entities:
            eid = entity[
                "entity_id"
            ]

            if eid in seen:
                continue

            seen.add(
                eid
            )

            subject = (
                BASE_IRI
                + "entity/"
                + _iri_escape(
                    eid
                )
            )

            entity_type = entity.get(
                "entity_type"
            )

            type_iri = TYPE_IRIS.get(
                entity_type,
                (
                    "https://aiforenergy.kz/ontology/Entity"
                )
            )

            label = (
                entity.get(
                    "resolved_name"
                )
                or entity.get(
                    "requested_name"
                )
                or ""
            )

            lines.append(
                f"<{subject}> "
                f"<http://www.w3.org/1999/02/22-rdf-syntax-ns#type> "
                f"<{type_iri}> ."
            )

            lines.append(
                f"<{subject}> "
                f"<http://www.w3.org/2000/01/rdf-schema#label> "
                f'"{_literal(label)}"@en .'
            )

            lines.append(
                f"<{subject}> "
                f"<https://aiforenergy.kz/ontology/entityId> "
                f'"{_literal(eid)}" .'
            )

        return (
            "\n".join(
                lines
            )
            + (
                "\n"
                if lines
                else ""
            )
        )

    def _statements_url(
        self,
    ) -> str:
        return (
            f"{self.base_url}"
            f"/repositories/"
            f"{self.repository}"
            f"/statements"
        )

    def apply(
        self,
        *,
        entities: list[dict],
        apply: bool,
    ):
        nt = self.build_ntriples(
            entities
        )

        export_path = Path(
            "storage/graph/export/web_semantic.nt"
        )

        export_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        export_path.write_text(
            nt,
            encoding="utf-8",
        )

        result = {
            "entities":
            len(
                {
                    item[
                        "entity_id"
                    ]
                    for item
                    in entities
                }
            ),

            "triples":
            len(
                [
                    line
                    for line
                    in nt.splitlines()
                    if line.strip()
                ]
            ),

            "relations":
            0,

            "named_graph":
            WEB_GRAPH,

            "loaded":
            False,

            "export_path":
            str(
                export_path
            ),
        }

        if not apply:
            return result

        statements_url = (
            self._statements_url()
        )

        params = {
            "context":
            f"<{WEB_GRAPH}>"
        }

        timeout = httpx.Timeout(
            60.0
        )

        with httpx.Client(
            timeout=timeout
        ) as client:
            # Replace ONLY the dedicated web graph.
            # Existing semantic/provenance named graphs are untouched.
            delete_response = client.delete(
                statements_url,
                params=params,
            )

            delete_response.raise_for_status()

            if nt:
                post_response = client.post(
                    statements_url,
                    params=params,
                    content=nt.encode(
                        "utf-8"
                    ),
                    headers={
                        "Content-Type":
                        "application/n-triples",
                    },
                )

                post_response.raise_for_status()

        result[
            "loaded"
        ] = True

        return result

    def count_graph_triples(
        self,
    ):
        query = (
            "SELECT (COUNT(*) AS ?count) "
            "WHERE { GRAPH <"
            + WEB_GRAPH
            + "> { ?s ?p ?o } }"
        )

        url = (
            f"{self.base_url}"
            f"/repositories/"
            f"{self.repository}"
        )

        with httpx.Client(
            timeout=30.0
        ) as client:
            response = client.post(
                url,
                data={
                    "query":
                    query,
                },
                headers={
                    "Accept":
                    "application/sparql-results+json",
                },
            )

            response.raise_for_status()

            payload = response.json()

        bindings = (
            payload.get(
                "results",
                {}
            )
            .get(
                "bindings",
                []
            )
        )

        if not bindings:
            return 0

        return int(
            bindings[
                0
            ][
                "count"
            ][
                "value"
            ]
        )
