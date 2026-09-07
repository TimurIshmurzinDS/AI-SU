from __future__ import annotations

import json
import os
from pathlib import Path

from src.web_pipeline.global_service import WebGlobalEntityIntegrationService

NUMERIC_UNITS = {"count", "MW", "GW", "TWh", "percent"}


class WebProjectionPreflight:
    def __init__(self, sources: list[str] | None = None):
        self.sources = sources or [
            "kegoc",
            "gem-hydropower",
            "iha-outlook-2025",
        ]

    def collect_web(self):
        numeric = []
        skipped = []
        entities = {}

        service = WebGlobalEntityIntegrationService()

        for source in self.sources:
            output, _path = service.resolve(
                source,
                apply=False,
            )

            for entity in output["entities"]:
                entities[entity["entity_id"]] = entity

            for fact in output["canonical_facts"]:
                unit = fact.get("unit")
                value = fact.get("value")

                if value is not None and unit in NUMERIC_UNITS:
                    numeric.append(fact)
                else:
                    skipped.append({
                        **fact,
                        "skip_reason": "NON_NUMERIC_OR_METADATA_FACT",
                    })

        return {
            "numeric_facts": numeric,
            "skipped_facts": skipped,
            "entities": list(entities.values()),
        }

    @staticmethod
    def _database_url():
        return (
            os.getenv("DWH_DATABASE_URL")
            or os.getenv("DATABASE_URL")
            or "postgresql://hydro:hydro@localhost:5433/hydro_dwh"
        )

    def inspect_postgres(self):
        try:
            import psycopg
        except Exception as exc:
            return {
                "ready": False,
                "error": f"psycopg import failed: {exc}",
            }

        database_url = self._database_url()

        try:
            with psycopg.connect(database_url) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        '''
                        SELECT
                            table_name,
                            column_name,
                            data_type,
                            is_nullable,
                            column_default
                        FROM information_schema.columns
                        WHERE table_schema = 'public'
                          AND table_name IN (
                              'dim_source',
                              'dim_document',
                              'dim_entity',
                              'dim_parameter',
                              'fact_observation',
                              'fact_provenance',
                              'dwh_load_log'
                          )
                        ORDER BY table_name, ordinal_position
                        '''
                    )

                    schema = {}
                    for row in cur.fetchall():
                        table_name, column_name, data_type, is_nullable, column_default = row
                        schema.setdefault(table_name, []).append({
                            "column": column_name,
                            "type": data_type,
                            "nullable": is_nullable,
                            "default": column_default,
                        })

                    counts = {}
                    for table_name in [
                        "dim_source",
                        "dim_document",
                        "dim_entity",
                        "dim_parameter",
                        "fact_observation",
                        "fact_provenance",
                    ]:
                        try:
                            cur.execute(
                                f'SELECT COUNT(*) FROM "{table_name}"'
                            )
                            counts[table_name] = cur.fetchone()[0]
                        except Exception:
                            conn.rollback()

                    return {
                        "ready": True,
                        "database_url": database_url,
                        "schema": schema,
                        "counts": counts,
                    }

        except Exception as exc:
            return {
                "ready": False,
                "database_url": database_url,
                "error": str(exc),
            }

    def inspect_graph(self):
        try:
            from src.graph.config import GraphDBConfig
            from src.graph.client import GraphDBClient

            config = GraphDBConfig()
            client = GraphDBClient(config)

            result = {
                "ready": True,
                "config_class": type(config).__name__,
                "client_class": type(client).__name__,
            }

            for attr in ["base_url", "repository", "repository_id"]:
                if hasattr(config, attr):
                    result[attr] = getattr(config, attr)

            return result

        except Exception as exc:
            return {
                "ready": False,
                "error": str(exc),
            }

    def run(self):
        result = {
            "web": self.collect_web(),
            "postgres": self.inspect_postgres(),
            "graph": self.inspect_graph(),
            "safety": {
                "writes_performed": False,
                "postgres_mutated": False,
                "graphdb_mutated": False,
                "registry_mutated": False,
            },
        }

        target = Path("storage/web_projection/preflight.json")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(
                result,
                ensure_ascii=False,
                indent=2,
                default=str,
            ),
            encoding="utf-8",
        )

        return result, target
