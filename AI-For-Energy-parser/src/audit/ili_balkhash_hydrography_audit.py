from __future__ import annotations

import csv
import io
import json
import os
import urllib.parse
import urllib.request


GRAPHDB_URL = os.getenv(
    "GRAPHDB_URL",
    "http://localhost:7201",
)
GRAPHDB_REPOSITORY = os.getenv(
    "GRAPHDB_REPOSITORY",
    "hydro-kg",
)
SEMANTIC_GRAPH = (
    "https://aiforenergy.kz/graph/semantic"
)

SPARQL_URL = (
    GRAPHDB_URL.rstrip("/")
    + "/repositories/"
    + GRAPHDB_REPOSITORY
)


def query(sparql: str) -> list[dict]:
    data = urllib.parse.urlencode({
        "query": sparql,
    }).encode("utf-8")

    request = urllib.request.Request(
        SPARQL_URL,
        data=data,
        headers={
            "Accept": "text/csv",
            "Content-Type":
                "application/x-www-form-urlencoded",
        },
        method="POST",
    )

    with urllib.request.urlopen(
        request,
        timeout=30,
    ) as response:
        text = response.read().decode(
            "utf-8"
        )

    return list(
        csv.DictReader(
            io.StringIO(text)
        )
    )


def main() -> None:
    counts = query(
        f"""
        PREFIX rdf:
          <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
        PREFIX sw:
          <https://aiforenergy.kz/ontology/>

        SELECT
          (COUNT(DISTINCT ?river) AS ?rivers)
          (COUNT(DISTINCT ?lake) AS ?lakes)
          (COUNT(DISTINCT ?reservoir) AS ?reservoirs)
          (COUNT(DISTINCT ?parameter) AS ?parameters)
          (COUNT(DISTINCT ?summary) AS ?summaries)
        WHERE {{
          GRAPH <{SEMANTIC_GRAPH}> {{
            OPTIONAL {{
              ?river rdf:type sw:River .
            }}
            OPTIONAL {{
              ?lake rdf:type sw:Lake .
            }}
            OPTIONAL {{
              ?reservoir rdf:type sw:Reservoir .
            }}
            OPTIONAL {{
              ?summary
                sw:forParameter
                ?parameter .
            }}
          }}
        }}
        """
    )

    predicates = query(
        f"""
        PREFIX sw:
          <https://aiforenergy.kz/ontology/>

        SELECT ?predicate (COUNT(*) AS ?count)
        WHERE {{
          GRAPH <{SEMANTIC_GRAPH}> {{
            ?s ?predicate ?o .
            VALUES ?predicate {{
              sw:flowsInto
              sw:tributaryOf
              sw:locatedOn
              sw:usesReservoir
              sw:observes
              sw:hasObservationSummary
              sw:forParameter
            }}
          }}
        }}
        GROUP BY ?predicate
        ORDER BY ?predicate
        """
    )

    topology = query(
        f"""
        PREFIX rdfs:
          <http://www.w3.org/2000/01/rdf-schema#>
        PREFIX sw:
          <https://aiforenergy.kz/ontology/>

        SELECT ?subjectLabel ?relation ?objectLabel
        WHERE {{
          GRAPH <{SEMANTIC_GRAPH}> {{
            ?s ?relation ?o .
            VALUES ?relation {{
              sw:flowsInto
              sw:tributaryOf
              sw:locatedOn
              sw:usesReservoir
            }}

            OPTIONAL {{
              ?s rdfs:label ?subjectLabel .
            }}
            OPTIONAL {{
              ?o rdfs:label ?objectLabel .
            }}
          }}
        }}
        ORDER BY ?relation ?subjectLabel
        """
    )

    report = (
        counts[0]
        if counts
        else {}
    )

    print(
        json.dumps(
            report,
            ensure_ascii=False,
            indent=2,
        )
    )

    print()
    print(
        "=== HYDROLOGY PREDICATES ==="
    )

    for row in predicates:
        print(
            f"{row['predicate']} = "
            f"{row['count']}"
        )

    print()
    print(
        "=== HYDROGRAPHY TOPOLOGY ==="
    )

    for row in topology:
        print(
            f"{row.get('subjectLabel')} "
            f"-> "
            f"{row.get('relation')} "
            f"-> "
            f"{row.get('objectLabel')}"
        )


if __name__ == "__main__":
    main()
