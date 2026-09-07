from __future__ import annotations

import json
import os
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv


load_dotenv()
GRAPHDB_URL = os.getenv("GRAPHDB_URL", "http://localhost:7201").rstrip("/")
REPOSITORY_ID = os.getenv("GRAPHDB_REPOSITORY", "hydro-kg")

SPARQL_ENDPOINT = (
    f"{GRAPHDB_URL}/repositories/{REPOSITORY_ID}"
)

OUTPUT_FILE = Path(
    "backend/graphdb/schema_snapshot.json"
)


class GraphDBError(RuntimeError):
    pass


class GraphDBClient:
    def __init__(
        self,
        endpoint: str = SPARQL_ENDPOINT,
        timeout: int = 60,
    ) -> None:
        self.endpoint = endpoint
        self.timeout = timeout

    def query(
        self,
        sparql: str,
    ) -> list[dict[str, Any]]:
        response = requests.post(
            self.endpoint,
            data={
                "query": sparql,
            },
            headers={
                "Accept":
                    "application/sparql-results+json",
            },
            timeout=self.timeout,
        )

        if not response.ok:
            raise GraphDBError(
                f"GraphDB query failed: "
                f"{response.status_code}\n"
                f"{response.text}"
            )

        payload = response.json()

        rows: list[dict[str, Any]] = []

        for binding in payload[
            "results"
        ]["bindings"]:
            row: dict[str, Any] = {}

            for key, value in binding.items():
                row[key] = {
                    "value": value.get("value"),
                    "type": value.get("type"),
                    "datatype": value.get("datatype"),
                    "xml:lang": value.get(
                        "xml:lang"
                    ),
                }

            rows.append(row)

        return rows


class GraphSchemaInspector:
    def __init__(
        self,
        client: GraphDBClient,
    ) -> None:
        self.client = client

    @staticmethod
    def value(
        row: dict[str, Any],
        key: str,
    ) -> str | None:
        item = row.get(key)

        if not item:
            return None

        return item.get("value")

    def repository_stats(
        self,
    ) -> dict[str, Any]:
        query = """
        SELECT
            (COUNT(*) AS ?triples)
            (COUNT(DISTINCT ?s) AS ?subjects)
            (COUNT(DISTINCT ?p) AS ?predicates)
            (COUNT(DISTINCT ?o) AS ?objects)
        WHERE {
            ?s ?p ?o .
        }
        """

        rows = self.client.query(query)

        if not rows:
            return {}

        row = rows[0]

        return {
            "triples": int(
                self.value(
                    row,
                    "triples",
                ) or 0
            ),
            "subjects": int(
                self.value(
                    row,
                    "subjects",
                ) or 0
            ),
            "predicates": int(
                self.value(
                    row,
                    "predicates",
                ) or 0
            ),
            "objects": int(
                self.value(
                    row,
                    "objects",
                ) or 0
            ),
        }

    def classes(
        self,
    ) -> list[dict[str, Any]]:
        query = """
        PREFIX rdf:
            <http://www.w3.org/1999/02/22-rdf-syntax-ns#>

        PREFIX rdfs:
            <http://www.w3.org/2000/01/rdf-schema#>

        SELECT
            ?class
            (SAMPLE(?labelValue) AS ?label)
            (COUNT(?entity) AS ?instances)
        WHERE {
            ?entity rdf:type ?class .

            OPTIONAL {
                ?class rdfs:label ?labelValue .
            }
        }
        GROUP BY ?class
        ORDER BY DESC(?instances)
        """

        rows = self.client.query(query)

        result = []

        for row in rows:
            result.append(
                {
                    "uri": self.value(
                        row,
                        "class",
                    ),
                    "label": self.value(
                        row,
                        "label",
                    ),
                    "instances": int(
                        self.value(
                            row,
                            "instances",
                        ) or 0
                    ),
                }
            )

        return result

    def predicates(
        self,
    ) -> list[dict[str, Any]]:
        query = """
        PREFIX rdfs:
            <http://www.w3.org/2000/01/rdf-schema#>

        SELECT
            ?predicate
            (SAMPLE(?labelValue) AS ?label)
            (COUNT(*) AS ?count)
        WHERE {
            ?s ?predicate ?o .

            OPTIONAL {
                ?predicate
                    rdfs:label
                    ?labelValue .
            }
        }
        GROUP BY ?predicate
        ORDER BY DESC(?count)
        """

        rows = self.client.query(query)

        result = []

        for row in rows:
            result.append(
                {
                    "uri": self.value(
                        row,
                        "predicate",
                    ),
                    "label": self.value(
                        row,
                        "label",
                    ),
                    "count": int(
                        self.value(
                            row,
                            "count",
                        ) or 0
                    ),
                }
            )

        return result

    def namespaces(
        self,
    ) -> list[dict[str, Any]]:
        uris_query = """
        SELECT DISTINCT ?uri
        WHERE {
            {
                ?uri ?p ?o .
                FILTER(isIRI(?uri))
            }

            UNION

            {
                ?s ?uri ?o .
                FILTER(isIRI(?uri))
            }

            UNION

            {
                ?s ?p ?uri .
                FILTER(isIRI(?uri))
            }
        }
        LIMIT 20000
        """

        rows = self.client.query(
            uris_query
        )

        counter: Counter[str] = Counter()

        for row in rows:
            uri = self.value(
                row,
                "uri",
            )

            if not uri:
                continue

            namespace = self.extract_namespace(
                uri
            )

            if namespace:
                counter[namespace] += 1

        return [
            {
                "namespace": namespace,
                "count": count,
            }
            for namespace, count
            in counter.most_common()
        ]

    @staticmethod
    def extract_namespace(
        uri: str,
    ) -> str | None:
        if "#" in uri:
            return (
                uri.rsplit("#", 1)[0]
                + "#"
            )

        if "/" in uri:
            return (
                uri.rsplit("/", 1)[0]
                + "/"
            )

        return None

    def class_properties(
        self,
    ) -> list[dict[str, Any]]:
        query = """
        PREFIX rdf:
            <http://www.w3.org/1999/02/22-rdf-syntax-ns#>

        SELECT
            ?class
            ?predicate
            (COUNT(*) AS ?count)
        WHERE {
            ?entity rdf:type ?class .
            ?entity ?predicate ?object .

            FILTER(
                ?predicate != rdf:type
            )
        }
        GROUP BY
            ?class
            ?predicate
        ORDER BY
            ?class
            DESC(?count)
        """

        rows = self.client.query(query)

        grouped: dict[
            str,
            list[dict[str, Any]]
        ] = defaultdict(list)

        for row in rows:
            class_uri = self.value(
                row,
                "class",
            )

            predicate_uri = self.value(
                row,
                "predicate",
            )

            if (
                not class_uri
                or not predicate_uri
            ):
                continue

            grouped[class_uri].append(
                {
                    "predicate":
                        predicate_uri,
                    "count": int(
                        self.value(
                            row,
                            "count",
                        ) or 0
                    ),
                }
            )

        return [
            {
                "class": class_uri,
                "properties": properties,
            }
            for class_uri, properties
            in grouped.items()
        ]

    def relationships(
        self,
    ) -> list[dict[str, Any]]:
        query = """
        PREFIX rdf:
            <http://www.w3.org/1999/02/22-rdf-syntax-ns#>

        SELECT
            ?subjectClass
            ?predicate
            ?objectClass
            (COUNT(*) AS ?count)
        WHERE {
            ?subject
                rdf:type
                ?subjectClass .

            ?subject
                ?predicate
                ?object .

            ?object
                rdf:type
                ?objectClass .

            FILTER(
                ?predicate != rdf:type
            )
        }
        GROUP BY
            ?subjectClass
            ?predicate
            ?objectClass
        ORDER BY DESC(?count)
        """

        rows = self.client.query(query)

        result = []

        for row in rows:
            result.append(
                {
                    "subject_class":
                        self.value(
                            row,
                            "subjectClass",
                        ),
                    "predicate":
                        self.value(
                            row,
                            "predicate",
                        ),
                    "object_class":
                        self.value(
                            row,
                            "objectClass",
                        ),
                    "count": int(
                        self.value(
                            row,
                            "count",
                        ) or 0
                    ),
                }
            )

        return result

    def datatype_patterns(
        self,
    ) -> list[dict[str, Any]]:
        query = """
        SELECT
            ?predicate
            ?datatype
            (COUNT(*) AS ?count)
        WHERE {
            ?s ?predicate ?value .

            FILTER(
                isLiteral(?value)
            )

            BIND(
                DATATYPE(?value)
                AS ?datatype
            )
        }
        GROUP BY
            ?predicate
            ?datatype
        ORDER BY DESC(?count)
        """

        rows = self.client.query(query)

        result = []

        for row in rows:
            result.append(
                {
                    "predicate":
                        self.value(
                            row,
                            "predicate",
                        ),
                    "datatype":
                        self.value(
                            row,
                            "datatype",
                        ),
                    "count": int(
                        self.value(
                            row,
                            "count",
                        ) or 0
                    ),
                }
            )

        return result

    def languages(
        self,
    ) -> list[dict[str, Any]]:
        query = """
        SELECT
            ?language
            (COUNT(*) AS ?count)
        WHERE {
            ?s ?p ?value .

            FILTER(
                isLiteral(?value)
            )

            BIND(
                LANG(?value)
                AS ?language
            )

            FILTER(
                STRLEN(?language) > 0
            )
        }
        GROUP BY ?language
        ORDER BY DESC(?count)
        """

        rows = self.client.query(query)

        return [
            {
                "language": self.value(
                    row,
                    "language",
                ),
                "count": int(
                    self.value(
                        row,
                        "count",
                    ) or 0
                ),
            }
            for row in rows
        ]

    def sample_entities(
        self,
        limit_per_class: int = 5,
        max_classes: int = 30,
    ) -> list[dict[str, Any]]:
        all_classes = self.classes()

        selected_classes = all_classes[
            :max_classes
        ]

        result = []

        for class_info in selected_classes:
            class_uri = class_info[
                "uri"
            ]

            if not class_uri:
                continue

            query = f"""
            PREFIX rdf:
                <http://www.w3.org/1999/02/22-rdf-syntax-ns#>

            PREFIX rdfs:
                <http://www.w3.org/2000/01/rdf-schema#>

            SELECT
                ?entity
                ?label
            WHERE {{
                ?entity
                    rdf:type
                    <{class_uri}> .

                OPTIONAL {{
                    ?entity
                        rdfs:label
                        ?label .
                }}
            }}
            LIMIT {limit_per_class}
            """

            rows = self.client.query(
                query
            )

            entities = []

            for row in rows:
                entities.append(
                    {
                        "uri":
                            self.value(
                                row,
                                "entity",
                            ),
                        "label":
                            self.value(
                                row,
                                "label",
                            ),
                    }
                )

            result.append(
                {
                    "class": class_uri,
                    "class_label":
                        class_info.get(
                            "label"
                        ),
                    "instances":
                        class_info.get(
                            "instances"
                        ),
                    "samples": entities,
                }
            )

        return result

    def snapshot(
        self,
    ) -> dict[str, Any]:
        print(
            "1/8 Repository stats..."
        )
        stats = self.repository_stats()

        print(
            "2/8 Classes..."
        )
        classes = self.classes()

        print(
            "3/8 Predicates..."
        )
        predicates = self.predicates()

        print(
            "4/8 Namespaces..."
        )
        namespaces = self.namespaces()

        print(
            "5/8 Class properties..."
        )
        class_properties = (
            self.class_properties()
        )

        print(
            "6/8 Relationships..."
        )
        relationships = (
            self.relationships()
        )

        print(
            "7/8 Datatypes/languages..."
        )
        datatypes = (
            self.datatype_patterns()
        )

        languages = self.languages()

        print(
            "8/8 Sample entities..."
        )
        samples = self.sample_entities()

        return {
            "graphdb": {
                "url": GRAPHDB_URL,
                "repository":
                    REPOSITORY_ID,
                "endpoint":
                    SPARQL_ENDPOINT,
            },
            "stats": stats,
            "classes": classes,
            "predicates": predicates,
            "namespaces": namespaces,
            "class_properties":
                class_properties,
            "relationships":
                relationships,
            "datatype_patterns":
                datatypes,
            "languages": languages,
            "sample_entities":
                samples,
        }


def main() -> None:
    print("=" * 70)
    print(
        "AI Energy KZ - GraphDB Schema Inspector"
    )
    print("=" * 70)

    client = GraphDBClient()

    inspector = GraphSchemaInspector(
        client
    )

    try:
        snapshot = (
            inspector.snapshot()
        )
    except requests.ConnectionError:
        print()
        print(
            "ERROR: Cannot connect to GraphDB."
        )
        print(
            f"Expected endpoint: "
            f"{SPARQL_ENDPOINT}"
        )
        print()
        print(
            "Check that GraphDB is running:"
        )
        print(
            "  docker ps"
        )
        raise SystemExit(1)

    except GraphDBError as exc:
        print()
        print(str(exc))
        raise SystemExit(1)

    OUTPUT_FILE.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    OUTPUT_FILE.write_text(
        json.dumps(
            snapshot,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print()
    print("=" * 70)
    print("DONE")
    print("=" * 70)

    stats = snapshot["stats"]

    print(
        f"Triples:    "
        f"{stats.get('triples', 0):,}"
    )
    print(
        f"Subjects:   "
        f"{stats.get('subjects', 0):,}"
    )
    print(
        f"Predicates: "
        f"{stats.get('predicates', 0):,}"
    )
    print(
        f"Classes:    "
        f"{len(snapshot['classes']):,}"
    )

    print()
    print(
        f"Saved to: {OUTPUT_FILE}"
    )

    print()
    print("Top classes:")

    for item in snapshot[
        "classes"
    ][:15]:
        print(
            f"  {item['instances']:>8}  "
            f"{item['uri']}"
        )


if __name__ == "__main__":
    main()
