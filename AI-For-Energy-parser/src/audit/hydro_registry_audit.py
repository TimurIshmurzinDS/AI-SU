from __future__ import annotations

import csv
import io
import json
import os
import urllib.parse
import urllib.request

from src.dwh.config import DWHConfig
from src.dwh.db import connect
from src.dwh.hydro_registry import ensure_schema


SOURCE_NAME = "kz-renewable-registry-hydro"

GRAPHDB_URL = os.getenv(
    "GRAPHDB_URL",
    "http://localhost:7201",
)
GRAPHDB_REPOSITORY = os.getenv(
    "GRAPHDB_REPOSITORY",
    "hydro-kg",
)

SPARQL_URL = (
    GRAPHDB_URL.rstrip("/")
    + "/repositories/"
    + GRAPHDB_REPOSITORY
)

SEMANTIC_GRAPH = (
    "https://aiforenergy.kz/graph/semantic"
)


def _query_graphdb(query: str) -> list[dict]:
    payload = urllib.parse.urlencode({
        "query": query,
    }).encode("utf-8")

    request = urllib.request.Request(
        SPARQL_URL,
        data=payload,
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
    config = DWHConfig.from_env()
    ensure_schema(config)

    report = {}

    with connect(config) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*)
                FROM dim_hydro_registry_contact
                WHERE source_name = %s
                """,
                (SOURCE_NAME,),
            )
            report["pg_contacts"] = (
                int(
                    cur.fetchone()[0]
                )
            )

            cur.execute(
                """
                SELECT COUNT(DISTINCT station_entity_id)
                FROM dim_hydro_registry_contact
                WHERE source_name = %s
                """,
                (SOURCE_NAME,),
            )
            report[
                "pg_unique_stations"
            ] = int(
                cur.fetchone()[0]
            )

            cur.execute(
                """
                SELECT COUNT(*)
                FROM fact_hydropower_generation_quarterly
                WHERE source_name = %s
                """,
                (SOURCE_NAME,),
            )
            report[
                "pg_generation_rows"
            ] = int(
                cur.fetchone()[0]
            )

            cur.execute(
                """
                SELECT COUNT(*)
                FROM dim_hydro_registry_contact
                WHERE source_name = %s
                  AND jsonb_array_length(
                        phone_parse_warnings
                      ) > 0
                """,
                (SOURCE_NAME,),
            )
            report[
                "pg_contacts_with_phone_warnings"
            ] = int(
                cur.fetchone()[0]
            )

            cur.execute(
                """
                SELECT COUNT(*)
                FROM vw_hydro_registry_directory
                """
            )
            report[
                "pg_directory_rows"
            ] = int(
                cur.fetchone()[0]
            )

            cur.execute(
                """
                SELECT
                    station_name,
                    organization_name,
                    bin,
                    phones::text,
                    emails::text,
                    administrative_address,
                    capacity_mw,
                    latitude,
                    longitude,
                    source_row
                FROM vw_hydro_registry_directory
                ORDER BY source_row
                """
            )

            directory = [
                {
                    "station_name":
                        row[0],
                    "organization_name":
                        row[1],
                    "bin":
                        row[2],
                    "phones":
                        row[3],
                    "emails":
                        row[4],
                    "administrative_address":
                        row[5],
                    "capacity_mw":
                        row[6],
                    "latitude":
                        row[7],
                    "longitude":
                        row[8],
                    "source_row":
                        row[9],
                }
                for row in cur.fetchall()
            ]

    registered = _query_graphdb(
        f"""
        PREFIX rdf:
          <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
        PREFIX rdfs:
          <http://www.w3.org/2000/01/rdf-schema#>
        PREFIX sw:
          <https://aiforenergy.kz/ontology/>

        SELECT
            ?plantLabel
            ?orgLabel
        WHERE {{
            GRAPH <{SEMANTIC_GRAPH}> {{
                ?plant rdf:type sw:HydropowerPlant .
                ?plant sw:registeredTo ?org .
                OPTIONAL {{
                    ?plant rdfs:label ?plantLabel .
                }}
                OPTIONAL {{
                    ?org rdfs:label ?orgLabel .
                }}
            }}
        }}
        ORDER BY ?plantLabel
        """
    )

    graph_counts = _query_graphdb(
        f"""
        PREFIX rdf:
          <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
        PREFIX sw:
          <https://aiforenergy.kz/ontology/>

        SELECT
            (COUNT(DISTINCT ?plant) AS ?plants)
            (COUNT(DISTINCT ?registeredPlant)
                AS ?registeredPlants)
        WHERE {{
            GRAPH <{SEMANTIC_GRAPH}> {{
                OPTIONAL {{
                    ?plant rdf:type sw:HydropowerPlant .
                }}
                OPTIONAL {{
                    ?registeredPlant
                        sw:registeredTo
                        ?org .
                }}
            }}
        }}
        """
    )

    if graph_counts:
        report[
            "graph_hydropower_plants"
        ] = int(
            graph_counts[0].get(
                "plants",
                0,
            )
            or 0
        )
        report[
            "graph_registered_plants"
        ] = int(
            graph_counts[0].get(
                "registeredPlants",
                0,
            )
            or 0
        )

    report[
        "graph_registered_edges"
    ] = len(
        registered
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
        "=== DWH HYDRO REGISTRY DIRECTORY ==="
    )

    for row in directory:
        print(
            f"row={row['source_row']} | "
            f"{row['station_name']} | "
            f"org={row['organization_name']} | "
            f"BIN={row['bin']} | "
            f"{row['capacity_mw']} MW | "
            f"{row['latitude']},{row['longitude']}"
        )

    print()
    print(
        "=== GRAPHDB REGISTERED_TO ==="
    )

    for row in registered:
        print(
            f"{row.get('plantLabel')} "
            f"-> registeredTo -> "
            f"{row.get('orgLabel')}"
        )


if __name__ == "__main__":
    main()
