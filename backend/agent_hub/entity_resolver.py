"""Bounded canonical entity resolution for planner surface forms."""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any

from sqlalchemy import text

from .retrieval import _dwh_engine
from .retrieval import run_readonly_sql
from .semantic_similarity import cosine_rank


TYPE_HINTS: dict[str, tuple[str, ...]] = {
    "river": ("river",),
    "lake": ("lake",),
    "reservoir": ("reservoir",),
    "hydrological_station": ("hydrological_station",),
    "hpp": ("hydropower_plant", "energy_facility"),
    "region": ("region",),
}


def normalize_surface(value: str) -> str:
    text_value = unicodedata.normalize("NFKC", str(value or "")).casefold().replace("ё", "е")
    return " ".join(re.sub(r"[^\w\-]+", " ", text_value, flags=re.UNICODE).split())


def resolve_surface(surface: str, type_hint: str | None = None, *, limit: int = 8) -> list[dict[str, Any]]:
    normalized = normalize_surface(surface)
    if not normalized or len(normalized) > 160:
        return []
    # The broad candidate fetch is parameterized and bounded.  Ranking and
    # ambiguity handling happen in Python; no planner-provided SQL is used.
    token = max(normalized.split(), key=len)
    stem = token[:2]
    pattern = f"%{stem}%"
    prefix = f"{stem}%"
    allowed_types = TYPE_HINTS.get(str(type_hint or "").casefold())
    type_clause = ""
    if allowed_types:
        type_clause = " AND e.entity_type IN (" + ",".join(f"'{value}'" for value in allowed_types) + ")"
    sql = text("""
        SELECT e.entity_id, e.entity_type, e.canonical_name, e.normalized_name,
               a.alias, a.normalized_alias
        FROM dim_entity e
        LEFT JOIN bridge_entity_alias a ON a.entity_id = e.entity_id
        WHERE (e.normalized_name ILIKE :pattern OR a.normalized_alias ILIKE :pattern)
        """ + type_clause + """
        UNION
        SELECT e.entity_id, e.entity_type, e.canonical_name, e.normalized_name,
               s.water_object_name AS alias, LOWER(s.water_object_name) AS normalized_alias
        FROM dim_entity e
        JOIN bridge_energy_relation r ON r.object_entity_id = e.entity_id
             AND r.predicate = 'LOCATED_ON' AND r.relation_status = 'ACTIVE'
        JOIN dim_hydrological_station s ON s.station_entity_id = r.subject_entity_id
        WHERE e.entity_type = 'river'
          AND (r.metadata->>'source_backed' = 'true'
               OR (r.metadata->>'source_backed' IS DISTINCT FROM 'false'
                   AND r.metadata->>'semantic_origin' = 'hydropost_registry_explicit'))
          AND (e.normalized_name ILIKE :pattern OR s.water_object_name ILIKE :pattern)
        """ + type_clause + """
        ORDER BY canonical_name
        LIMIT 250
    """)
    with _dwh_engine().connect() as connection:
        rows = [dict(row) for row in connection.execute(
            sql, {"pattern": pattern, "prefix": prefix}
        ).mappings()]
    candidates: dict[str, dict[str, Any]] = {}
    for row in rows:
        if allowed_types and row.get("entity_type") not in allowed_types:
            continue
        names = [row.get("normalized_name"), row.get("normalized_alias"), row.get("canonical_name"), row.get("alias")]
        normalized_names = [normalize_surface(name) for name in names if name]
        score = max(
            max(
                SequenceMatcher(None, normalized, candidate).ratio(),
                SequenceMatcher(None, normalized, candidate.split()[0]).ratio() if candidate.split() else 0.0,
                1.0 if normalized == candidate else 0.0,
            )
            for candidate in normalized_names
        )
        if score < 0.55:
            continue
        entity_id = str(row["entity_id"])
        current = candidates.get(entity_id)
        alias_value = str(row.get("alias") or "").strip()
        if current is None or score > current["score"]:
            existing_aliases = list(current.get("aliases") or []) if current else []
            if alias_value and alias_value not in existing_aliases:
                existing_aliases.append(alias_value)
            candidates[entity_id] = {
                "entity_id": entity_id,
                "entity_type": row.get("entity_type"),
                "canonical_name": row.get("canonical_name"),
                "matched_alias": row.get("alias"),
                "aliases": existing_aliases,
                "score": round(score, 4),
            }
        elif alias_value and alias_value not in current.get("aliases", []):
            current.setdefault("aliases", []).append(alias_value)
    return sorted(candidates.values(), key=lambda item: (-item["score"], str(item["canonical_name"])))[:limit]


def resolve_water_object_names(surface: str, *, limit: int = 3) -> list[str]:
    """Resolve a river/lake surface against names actually used by observations."""
    normalized = normalize_surface(surface)
    rows = run_readonly_sql(
        "SELECT DISTINCT water_object_name FROM vw_hydropost_observations "
        "WHERE water_object_name IS NOT NULL ORDER BY water_object_name",
        limit=250,
    ).get("rows") or []
    names = [str(row.get("water_object_name") or "") for row in rows if row.get("water_object_name")]
    cosine_scores = {hit.value: hit.cosine_score for hit in cosine_rank(surface, names, top_k=20, threshold=0.1)}
    ranked: list[tuple[float, str]] = []
    for row in rows:
        name = str(row.get("water_object_name") or "")
        candidate = normalize_surface(name)
        if not candidate:
            continue
        first = candidate.split()[0]
        length_penalty = min(len(normalized), len(first)) / max(len(normalized), len(first))
        lexical_score = max(
            SequenceMatcher(None, normalized, candidate).ratio()
            * (min(len(normalized), len(candidate)) / max(len(normalized), len(candidate))),
            SequenceMatcher(None, normalized, first).ratio() * length_penalty,
        )
        score = 0.55 * lexical_score + 0.45 * cosine_scores.get(name, 0.0)
        if score >= 0.35:
            ranked.append((score, name))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    return [name for _, name in ranked[:limit]]
