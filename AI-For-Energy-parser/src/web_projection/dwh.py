from __future__ import annotations

import json
import os
from datetime import date
from typing import Any

import psycopg

from src.web_projection.ids import (
    asset_id,
    evidence_id,
    parameter_id,
    source_id,
)
from src.web_projection.models import ProjectionSummary
from src.web_projection.snapshot_provenance import (
    normalize_document_url,
    resolve_snapshot_metadata,
    snapshot_asset_id,
)


NUMERIC_UNITS = {
    "count",
    "MW",
    "GW",
    "TWh",
    "percent",
}


SOURCE_BASE_URLS = {
    "kegoc":
    "https://www.kegoc.kz",

    "gem-hydropower":
    "https://globalenergymonitor.org",

    "iha-outlook-2025":
    "https://www.hydropower.org",
}


class WebDWHProjector:
    def __init__(
        self,
        database_url: str | None = None,
    ):
        self.database_url = (
            database_url
            or os.getenv(
                "DWH_DATABASE_URL"
            )
            or os.getenv(
                "DATABASE_URL"
            )
            or "postgresql://hydro:hydro@localhost:5433/hydro_dwh"
        )

    @staticmethod
    def _json(value: dict) -> str:
        return json.dumps(
            value,
            ensure_ascii=False,
            default=str,
        )

    @staticmethod
    def _domain(
        source_name: str,
        parameter: str,
    ) -> str:
        if source_name == "kegoc":
            return "Energy"

        if parameter == "hydropower_generation":
            return "Hydropower"

        return "Hydropower"

    @staticmethod
    def _observation_date(
        fact: dict,
    ):
        value = fact.get(
            "observed_date"
        )

        if value:
            return value

        # Important: period_year alone is intentionally NOT
        # converted to YYYY-01-01.
        return None

    @staticmethod
    def _canonical_metadata(
        fact: dict,
    ) -> dict:
        metadata = dict(
            fact.get(
                "metadata"
            )
            or {}
        )

        period_year = fact.get(
            "period_year"
        )

        comparator = fact.get(
            "comparator"
        )

        if period_year is not None:
            metadata[
                "period_year"
            ] = period_year

            metadata[
                "temporal_precision"
            ] = "year"

        if comparator:
            metadata[
                "comparator"
            ] = comparator

        metadata[
            "source_name"
        ] = fact.get(
            "source_name"
        )

        metadata[
            "source_url"
        ] = fact.get(
            "source_url"
        )

        metadata[
            "projection"
        ] = "web_v13_4"

        return metadata

    def classify(
        self,
        facts: list[dict],
    ):
        numeric = []
        skipped = []

        for fact in facts:
            if (
                fact.get(
                    "value"
                )
                is not None
                and fact.get(
                    "unit"
                )
                in NUMERIC_UNITS
            ):
                numeric.append(
                    fact
                )
            else:
                skipped.append(
                    {
                        **fact,
                        "skip_reason":
                        "NON_NUMERIC_OR_METADATA_FACT",
                    }
                )

        return numeric, skipped

    def _exists(
        self,
        cur,
        table: str,
        column: str,
        value,
    ) -> bool:
        cur.execute(
            f'SELECT 1 FROM "{table}" WHERE "{column}" = %s LIMIT 1',
            (
                value,
            ),
        )

        return (
            cur.fetchone()
            is not None
        )

    def _ensure_source(
        self,
        cur,
        *,
        source_name: str,
        apply: bool,
        summary: ProjectionSummary,
    ):
        sid = source_id(
            source_name
        )

        if self._exists(
            cur,
            "dim_source",
            "source_id",
            sid,
        ):
            summary.sources_reused += 1
            return sid

        if apply:
            cur.execute(
                '''
                INSERT INTO dim_source (
                    source_id,
                    source_name,
                    source_type,
                    base_url,
                    metadata
                )
                VALUES (
                    %s,
                    %s,
                    %s,
                    %s,
                    %s::jsonb
                )
                ''',
                (
                    sid,
                    source_name,
                    "web",
                    SOURCE_BASE_URLS.get(
                        source_name
                    ),
                    self._json(
                        {
                            "projection":
                            "web_v13_4",
                        }
                    ),
                ),
            )

        summary.sources_inserted += 1

        return sid

    def _ensure_document(
        self,
        cur,
        *,
        source_name: str,
        source_url: str,
        sid: str,
        apply: bool,
        summary: ProjectionSummary,
        raw_sha256: str | None = None,
        bronze_path: str | None = None,
        retrieved_at: str | None = None,
    ):
        normalized_url = normalize_document_url(source_url)

        if raw_sha256:
            aid = snapshot_asset_id(
                source_name,
                normalized_url,
                raw_sha256,
            )
            provenance_mode = "SNAPSHOT_SHA256"
        else:
            aid = asset_id(
                source_name,
                normalized_url,
            )
            provenance_mode = "LEGACY_URL_ONLY"

        if self._exists(
            cur,
            "dim_document",
            "asset_id",
            aid,
        ):
            summary.documents_reused += 1
            return aid

        metadata = {
            "projection": "web_v13_9b",
            "provenance_mode": provenance_mode,
            "normalized_source_url": normalized_url,
            "raw_sha256": raw_sha256,
            "bronze_path": bronze_path,
            "retrieved_at": retrieved_at,
        }

        if apply:
            cur.execute(
                """
                INSERT INTO dim_document (
                    asset_id,
                    source_id,
                    original_filename,
                    source_url,
                    detected_format,
                    detected_mime_type,
                    sha256,
                    bronze_path,
                    retrieved_at,
                    metadata
                )
                VALUES (
                    %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s::jsonb
                )
                """,
                (
                    aid,
                    sid,
                    source_name + "_web_page",
                    normalized_url,
                    "html",
                    "text/html",
                    raw_sha256,
                    bronze_path,
                    retrieved_at,
                    self._json(metadata),
                ),
            )

        summary.documents_inserted += 1
        return aid

    def _ensure_entity(
        self,
        cur,
        *,
        fact: dict,
        apply: bool,
        summary: ProjectionSummary,
    ):
        entity_id = fact[
            "global_entity_id"
        ]

        if self._exists(
            cur,
            "dim_entity",
            "entity_id",
            entity_id,
        ):
            summary.entities_reused += 1
            return

        canonical_name = (
            fact.get(
                "resolved_canonical_name"
            )
            or fact.get(
                "subject_name"
            )
            or ""
        )

        normalized_name = (
            " ".join(
                canonical_name
                .strip()
                .split()
            )
            .casefold()
        )

        if apply:
            cur.execute(
                '''
                INSERT INTO dim_entity (
                    entity_id,
                    entity_type,
                    canonical_name,
                    normalized_name,
                    status,
                    metadata
                )
                VALUES (
                    %s,
                    %s,
                    %s,
                    %s,
                    %s,
                    %s::jsonb
                )
                ''',
                (
                    entity_id,
                    fact[
                        "subject_type"
                    ],
                    canonical_name,
                    normalized_name,
                    "ACTIVE",
                    self._json(
                        {
                            "projection":
                            "web_v13_4",

                            "source_name":
                            fact.get(
                                "source_name"
                            ),

                            "source_url":
                            fact.get(
                                "source_url"
                            ),
                        }
                    ),
                ),
            )

        summary.entities_inserted += 1

    def _ensure_parameter(
        self,
        cur,
        *,
        fact: dict,
        apply: bool,
        summary: ProjectionSummary,
    ):
        pid = parameter_id(
            fact[
                "parameter"
            ],
            fact.get(
                "unit"
            ),
        )

        if self._exists(
            cur,
            "dim_parameter",
            "parameter_id",
            pid,
        ):
            summary.parameters_reused += 1
            return pid

        domain = self._domain(
            fact[
                "source_name"
            ],
            fact[
                "parameter"
            ],
        )

        if apply:
            cur.execute(
                '''
                INSERT INTO dim_parameter (
                    parameter_id,
                    domain,
                    parameter_name,
                    canonical_unit,
                    value_type,
                    metadata
                )
                VALUES (
                    %s,
                    %s,
                    %s,
                    %s,
                    %s,
                    %s::jsonb
                )
                ''',
                (
                    pid,
                    domain,
                    fact[
                        "parameter"
                    ],
                    fact.get(
                        "unit"
                    ),
                    "numeric",
                    self._json(
                        {
                            "projection":
                            "web_v13_4",
                        }
                    ),
                ),
            )

        summary.parameters_inserted += 1

        return pid

    def _ensure_observation(
        self,
        cur,
        *,
        fact: dict,
        pid: str,
        apply: bool,
        summary: ProjectionSummary,
    ):
        fid = fact[
            "canonical_fact_id"
        ]

        if self._exists(
            cur,
            "fact_observation",
            "canonical_fact_id",
            fid,
        ):
            summary.observations_reused += 1
            return

        domain = self._domain(
            fact[
                "source_name"
            ],
            fact[
                "parameter"
            ],
        )

        if apply:
            cur.execute(
                '''
                INSERT INTO fact_observation (
                    canonical_fact_id,
                    entity_id,
                    parameter_id,
                    observation_date,
                    value_numeric,
                    value_text,
                    unit,
                    domain,
                    canonical_metadata
                )
                VALUES (
                    %s,
                    %s,
                    %s,
                    %s,
                    %s,
                    %s,
                    %s,
                    %s,
                    %s::jsonb
                )
                ''',
                (
                    fid,
                    fact[
                        "global_entity_id"
                    ],
                    pid,
                    self._observation_date(
                        fact
                    ),
                    fact.get(
                        "value"
                    ),
                    fact.get(
                        "value_text"
                    ),
                    fact.get(
                        "unit"
                    ),
                    domain,
                    self._json(
                        self._canonical_metadata(
                            fact
                        )
                    ),
                ),
            )

        summary.observations_inserted += 1

    def _ensure_provenance(
        self,
        cur,
        *,
        fact: dict,
        sid: str,
        aid: str,
        apply: bool,
        summary: ProjectionSummary,
    ):
        fid = fact[
            "canonical_fact_id"
        ]

        evid = evidence_id(
            fid,
            fact[
                "source_name"
            ],
        )

        cur.execute(
            '''
            SELECT 1
            FROM fact_provenance
            WHERE canonical_fact_id = %s
              AND asset_id = %s
              AND evidence_id = %s
            LIMIT 1
            ''',
            (
                fid,
                aid,
                evid,
            ),
        )

        if (
            cur.fetchone()
            is not None
        ):
            summary.provenance_reused += 1
            return

        metadata = {
            "projection":
            "web_v13_4",

            "source_url":
            fact.get(
                "source_url"
            ),

            "evidence_text":
            fact.get(
                "evidence_text"
            ),

            "comparator":
            fact.get(
                "comparator"
            ),

            "period_year":
            fact.get(
                "period_year"
            ),

            "document_asset_id":
            aid,
        }

        if apply:
            cur.execute(
                '''
                INSERT INTO fact_provenance (
                    canonical_fact_id,
                    asset_id,
                    source_id,
                    evidence_id,
                    validation_score,
                    metadata
                )
                VALUES (
                    %s,
                    %s,
                    %s,
                    %s,
                    %s,
                    %s::jsonb
                )
                ''',
                (
                    fid,
                    aid,
                    sid,
                    evid,
                    fact.get(
                        "confidence"
                    ),
                    self._json(
                        metadata
                    ),
                ),
            )

        summary.provenance_inserted += 1

    def project(
        self,
        *,
        facts: list[dict],
        apply: bool,
    ):
        numeric, skipped = (
            self.classify(
                facts
            )
        )

        summary = (
            ProjectionSummary()
        )

        summary.metadata_skipped = len(
            skipped
        )

        with psycopg.connect(
            self.database_url
        ) as conn:
            with conn.cursor() as cur:
                source_cache = {}
                document_cache = {}

                for fact in numeric:
                    source_name = fact[
                        "source_name"
                    ]

                    source_url = fact[
                        "source_url"
                    ]

                    if (
                        source_name
                        not in source_cache
                    ):
                        source_cache[
                            source_name
                        ] = self._ensure_source(
                            cur,
                            source_name=source_name,
                            apply=apply,
                            summary=summary,
                        )

                    sid = source_cache[
                        source_name
                    ]

                    snapshot = resolve_snapshot_metadata(
                        fact,
                        source_name=source_name,
                        source_url=source_url,
                    )

                    raw_sha256 = snapshot.get("sha256")
                    bronze_path = snapshot.get("bronze_path")
                    retrieved_at = snapshot.get("retrieved_at")

                    doc_key = (
                        source_name,
                        normalize_document_url(source_url),
                        raw_sha256 or "",
                    )

                    if (
                        doc_key
                        not in document_cache
                    ):
                        document_cache[
                            doc_key
                        ] = self._ensure_document(
                            cur,
                            source_name=source_name,
                            source_url=source_url,
                            sid=sid,
                            apply=apply,
                            summary=summary,
                            raw_sha256=raw_sha256,
                            bronze_path=bronze_path,
                            retrieved_at=retrieved_at,
                        )

                    aid = document_cache[
                        doc_key
                    ]

                    self._ensure_entity(
                        cur,
                        fact=fact,
                        apply=apply,
                        summary=summary,
                    )

                    pid = self._ensure_parameter(
                        cur,
                        fact=fact,
                        apply=apply,
                        summary=summary,
                    )

                    self._ensure_observation(
                        cur,
                        fact=fact,
                        pid=pid,
                        apply=apply,
                        summary=summary,
                    )

                    self._ensure_provenance(
                        cur,
                        fact=fact,
                        sid=sid,
                        aid=aid,
                        apply=apply,
                        summary=summary,
                    )

                if not apply:
                    conn.rollback()
                else:
                    conn.commit()

        return (
            summary,
            skipped,
        )

    def counts(self):
        tables = [
            "dim_source",
            "dim_document",
            "dim_entity",
            "dim_parameter",
            "fact_observation",
            "fact_provenance",
        ]

        output = {}

        with psycopg.connect(
            self.database_url
        ) as conn:
            with conn.cursor() as cur:
                for table in tables:
                    cur.execute(
                        f'SELECT COUNT(*) FROM "{table}"'
                    )

                    output[
                        table
                    ] = cur.fetchone()[
                        0
                    ]

        return output
