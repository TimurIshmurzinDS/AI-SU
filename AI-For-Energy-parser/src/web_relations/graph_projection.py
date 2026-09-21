from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.parse import quote

import httpx

from src.canonical.relations import (
    CanonicalAssertion,
    CanonicalRelation,
)


RELATIONS_GRAPH = (
    "https://aiforenergy.kz/graph/web-relations"
)

ASSERTIONS_GRAPH = (
    "https://aiforenergy.kz/graph/web-assertions"
)

BASE_IRI = (
    "https://aiforenergy.kz/resource/"
)

ONTOLOGY = (
    "https://aiforenergy.kz/ontology/"
)

SEMANTIC_RELATIONS = Path(
    "storage/canonical/semantic/relations.jsonl"
)

SEMANTIC_ASSERTIONS = Path(
    "storage/canonical/semantic/assertions.jsonl"
)


def _escape_iri_part(
    value: str,
) -> str:
    return quote(
        value,
        safe="",
    )


def _literal(
    value: str,
) -> str:
    return (
        str(
            value
        )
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


def _entity_iri(
    entity_id: str,
) -> str:
    return (
        BASE_IRI
        + "entity/"
        + _escape_iri_part(
            entity_id
        )
    )


def _relation_iri(
    relation_id: str,
) -> str:
    return (
        BASE_IRI
        + "relation/"
        + _escape_iri_part(
            relation_id
        )
    )


def _assertion_iri(
    assertion_id: str,
) -> str:
    return (
        BASE_IRI
        + "assertion/"
        + _escape_iri_part(
            assertion_id
        )
    )


def _asset_iri(
    asset_id: str,
) -> str:
    return (
        BASE_IRI
        + "asset/"
        + _escape_iri_part(
            asset_id
        )
    )


def _evidence_iri(
    evidence_id: str,
) -> str:
    return (
        BASE_IRI
        + "evidence/"
        + _escape_iri_part(
            evidence_id
        )
    )


def _predicate_iri(
    predicate: str,
) -> str:
    return (
        ONTOLOGY
        + _escape_iri_part(
            predicate
        )
    )


def _serialize_unique(lines: list[str]) -> str:
    """Serialize RDF set semantics without duplicate N-Triples lines.

    Multiple provenance-bearing relation resources may legitimately reify the
    same semantic edge. GraphDB stores that edge once, so counting raw lines
    made a correct load look incomplete.
    """
    unique_lines = list(dict.fromkeys(lines))
    return "\n".join(unique_lines) + ("\n" if unique_lines else "")


def _load_models(
    path: Path,
    model_cls,
):
    result = []

    if not path.exists():
        return result

    for line_number, line in enumerate(
        path.read_text(
            encoding="utf-8"
        ).splitlines(),
        start=1,
    ):
        if not line.strip():
            continue

        payload = json.loads(
            line
        )

        try:
            model = model_cls.model_validate(
                payload
            )
        except Exception as exc:
            raise RuntimeError(
                f"Invalid canonical record in {path} "
                f"line {line_number}: {exc}"
            ) from exc

        result.append(
            model
        )

    return result


class WebRelationGraphProjector:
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

    def load_web_records(
        self,
    ):
        relations = [
            relation
            for relation
            in _load_models(
                SEMANTIC_RELATIONS,
                CanonicalRelation,
            )
            if (
                relation.metadata.get(
                    "projection_source"
                )
                == "web_relations_v13_6b"
            )
        ]

        relation_ids = {
            relation.relation_id
            for relation
            in relations
        }

        assertions = [
            assertion
            for assertion
            in _load_models(
                SEMANTIC_ASSERTIONS,
                CanonicalAssertion,
            )
            if (
                assertion.relation_id
                in relation_ids
                and assertion.metadata.get(
                    "projection_source"
                )
                == "web_relations_v13_6b"
            )
        ]

        return (
            relations,
            assertions,
        )

    @staticmethod
    def build_relation_ntriples(
        relations: list[CanonicalRelation],
    ) -> str:
        lines = []

        for relation in relations:
            subject = _entity_iri(
                relation.subject_entity_id
            )

            object_ = _entity_iri(
                relation.object_entity_id
            )

            predicate = _predicate_iri(
                relation.predicate
            )

            relation_node = _relation_iri(
                relation.relation_id
            )

            lines.extend(
                [
                    (
                        f"<{subject}> "
                        f"<{predicate}> "
                        f"<{object_}> ."
                    ),
                    (
                        f"<{relation_node}> "
                        f"<http://www.w3.org/1999/02/22-rdf-syntax-ns#type> "
                        f"<{ONTOLOGY}CanonicalRelation> ."
                    ),
                    (
                        f"<{relation_node}> "
                        f"<{ONTOLOGY}relationId> "
                        f'"{_literal(relation.relation_id)}" .'
                    ),
                    (
                        f"<{relation_node}> "
                        f"<{ONTOLOGY}subject> "
                        f"<{subject}> ."
                    ),
                    (
                        f"<{relation_node}> "
                        f"<{ONTOLOGY}predicate> "
                        f"<{predicate}> ."
                    ),
                    (
                        f"<{relation_node}> "
                        f"<{ONTOLOGY}object> "
                        f"<{object_}> ."
                    ),
                    (
                        f"<{relation_node}> "
                        f"<{ONTOLOGY}status> "
                        f'"{_literal(relation.status)}" .'
                    ),
                ]
            )

        return _serialize_unique(lines)

    @staticmethod
    def build_assertion_ntriples(
        assertions: list[CanonicalAssertion],
    ) -> str:
        lines = []

        for assertion in assertions:
            assertion_node = _assertion_iri(
                assertion.assertion_id
            )

            relation_node = _relation_iri(
                assertion.relation_id
            )

            asset_node = _asset_iri(
                assertion.asset_id
            )

            lines.extend(
                [
                    (
                        f"<{assertion_node}> "
                        f"<http://www.w3.org/1999/02/22-rdf-syntax-ns#type> "
                        f"<{ONTOLOGY}CanonicalAssertion> ."
                    ),
                    (
                        f"<{assertion_node}> "
                        f"<{ONTOLOGY}assertionId> "
                        f'"{_literal(assertion.assertion_id)}" .'
                    ),
                    (
                        f"<{assertion_node}> "
                        f"<{ONTOLOGY}assertsRelation> "
                        f"<{relation_node}> ."
                    ),
                    (
                        f"<{assertion_node}> "
                        f"<{ONTOLOGY}sourceAsset> "
                        f"<{asset_node}> ."
                    ),
                    (
                        f"<{assertion_node}> "
                        f"<{ONTOLOGY}confidence> "
                        f'"{assertion.confidence}"^^'
                        f'<http://www.w3.org/2001/XMLSchema#double> .'
                    ),
                    (
                        f"<{assertion_node}> "
                        f"<{ONTOLOGY}extractionMethod> "
                        f'"{_literal(assertion.extraction_method)}" .'
                    ),
                ]
            )

            if assertion.source_name:
                lines.append(
                    (
                        f"<{assertion_node}> "
                        f"<{ONTOLOGY}sourceName> "
                        f'"{_literal(assertion.source_name)}" .'
                    )
                )

            if assertion.source_text:
                lines.append(
                    (
                        f"<{assertion_node}> "
                        f"<{ONTOLOGY}sourceText> "
                        f'"{_literal(assertion.source_text)}" .'
                    )
                )

            source_url = (
                assertion.metadata.get(
                    "source_url"
                )
            )

            if source_url:
                lines.append(
                    (
                        f"<{assertion_node}> "
                        f"<{ONTOLOGY}sourceUrl> "
                        f'"{_literal(source_url)}" .'
                    )
                )

            for evidence_id in assertion.evidence_ids:
                lines.append(
                    (
                        f"<{assertion_node}> "
                        f"<{ONTOLOGY}supportedBy> "
                        f"<{_evidence_iri(evidence_id)}> ."
                    )
                )

        return _serialize_unique(lines)

    def _statements_url(
        self,
    ) -> str:
        return (
            f"{self.base_url}"
            f"/repositories/"
            f"{self.repository}"
            f"/statements"
        )

    def _repository_url(
        self,
    ) -> str:
        return (
            f"{self.base_url}"
            f"/repositories/"
            f"{self.repository}"
        )

    def _replace_named_graph(
        self,
        *,
        graph_iri: str,
        ntriples: str,
    ):
        url = self._statements_url()

        params = {
            "context":
            f"<{graph_iri}>"
        }

        with httpx.Client(
            timeout=60.0
        ) as client:
            response = client.delete(
                url,
                params=params,
            )

            response.raise_for_status()

            if ntriples:
                response = client.post(
                    url,
                    params=params,
                    content=ntriples.encode(
                        "utf-8"
                    ),
                    headers={
                        "Content-Type":
                        "application/n-triples",
                    },
                )

                response.raise_for_status()

    def count_graph(
        self,
        graph_iri: str,
    ) -> int:
        query = (
            "SELECT (COUNT(*) AS ?count) "
            "WHERE { GRAPH <"
            + graph_iri
            + "> { ?s ?p ?o } }"
        )

        with httpx.Client(
            timeout=30.0
        ) as client:
            response = client.post(
                self._repository_url(),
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
            payload
            .get(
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

    def count_repository(
        self,
    ) -> int:
        query = (
            "SELECT (COUNT(*) AS ?count) "
            "WHERE { ?s ?p ?o }"
        )

        with httpx.Client(
            timeout=30.0
        ) as client:
            response = client.post(
                self._repository_url(),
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
            payload
            .get(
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

    def run(
        self,
        *,
        apply: bool,
    ):
        relations, assertions = (
            self.load_web_records()
        )

        relation_nt = (
            self.build_relation_ntriples(
                relations
            )
        )

        assertion_nt = (
            self.build_assertion_ntriples(
                assertions
            )
        )

        export_dir = Path(
            "storage/graph/export"
        )

        export_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        relation_export = (
            export_dir
            / "web_relations.nt"
        )

        assertion_export = (
            export_dir
            / "web_assertions.nt"
        )

        relation_export.write_text(
            relation_nt,
            encoding="utf-8",
        )

        assertion_export.write_text(
            assertion_nt,
            encoding="utf-8",
        )

        relation_triples = len(
            [
                line
                for line
                in relation_nt.splitlines()
                if line.strip()
            ]
        )

        assertion_triples = len(
            [
                line
                for line
                in assertion_nt.splitlines()
                if line.strip()
            ]
        )

        before = {
            "relations_graph":
            self.count_graph(
                RELATIONS_GRAPH
            ),

            "assertions_graph":
            self.count_graph(
                ASSERTIONS_GRAPH
            ),

            "repository":
            self.count_repository(),
        }

        if apply:
            self._replace_named_graph(
                graph_iri=RELATIONS_GRAPH,
                ntriples=relation_nt,
            )

            self._replace_named_graph(
                graph_iri=ASSERTIONS_GRAPH,
                ntriples=assertion_nt,
            )

        after = {
            "relations_graph":
            self.count_graph(
                RELATIONS_GRAPH
            ),

            "assertions_graph":
            self.count_graph(
                ASSERTIONS_GRAPH
            ),

            "repository":
            self.count_repository(),
        }

        if apply:
            if (
                after[
                    "relations_graph"
                ]
                != relation_triples
            ):
                raise RuntimeError(
                    "GraphDB relation triple count mismatch."
                )

            if (
                after[
                    "assertions_graph"
                ]
                != assertion_triples
            ):
                raise RuntimeError(
                    "GraphDB assertion triple count mismatch."
                )

        return {
            "mode":
            (
                "APPLY"
                if apply
                else "DRY_RUN"
            ),

            "relations":
            len(
                relations
            ),

            "assertions":
            len(
                assertions
            ),

            "relation_triples_exported":
            relation_triples,

            "assertion_triples_exported":
            assertion_triples,

            "before":
            before,

            "after":
            after,

            "loaded":
            apply,

            "relations_graph":
            RELATIONS_GRAPH,

            "assertions_graph":
            ASSERTIONS_GRAPH,

            "existing_semantic_graphs_cleared":
            False,

            "relation_export":
            str(
                relation_export
            ),

            "assertion_export":
            str(
                assertion_export
            ),
        }
