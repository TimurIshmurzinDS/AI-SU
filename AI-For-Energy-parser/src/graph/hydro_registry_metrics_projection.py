from __future__ import annotations

import hashlib
import json
from pathlib import Path

from src.dwh.config import DWHConfig
from src.dwh.db import connect
from src.dwh.hydro_registry import ensure_schema
from src.graph import vocab
from src.graph.iris import entity_iri
from src.graph.ntriples import triple

SOURCE_NAME = "kz-renewable-registry-hydro"
SEMANTIC_PATH = Path("storage/graph/export/semantic.nt")
PROVENANCE_PATH = Path("storage/graph/export/provenance.nt")
MARKER_BASE = "https://aiforenergy.kz/id/registry-metric-assertion/"


def _read(path: Path) -> set[str]:
    if not path.exists():
        raise FileNotFoundError(f"{path} missing; run graph-build first")
    return {x.strip() for x in path.read_text(encoding="utf-8").splitlines() if x.strip()}


def _aid(station: str, metric: str, row: int | None) -> str:
    payload = f"{SOURCE_NAME}|{station}|{metric}|{row}"
    return MARKER_BASE + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def augment() -> dict:
    semantic = _read(SEMANTIC_PATH)
    provenance = _read(PROVENANCE_PATH)
    predicates = {vocab.EMPLOYEE_COUNT, vocab.FEMALE_EMPLOYEE_COUNT, vocab.MALE_EMPLOYEE_COUNT}
    semantic = {line for line in semantic if not any(f"<{p}>" in line for p in predicates)}
    provenance = {line for line in provenance if MARKER_BASE not in line}

    config = DWHConfig.from_env()
    ensure_schema(config)
    with connect(config) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT station_entity_id, female_jobs, male_jobs, total_jobs,
                       total_jobs_derivation, source_row, quality_flags, metadata
                FROM fact_hydropower_workforce
                WHERE source_name = %s
                ORDER BY source_row
                """,
                (SOURCE_NAME,),
            )
            rows = cur.fetchall()

    counts = {"workforce_rows": len(rows), "jobCount_triples": 0, "femaleJobCount_triples": 0, "maleJobCount_triples": 0, "provenance_assertions": 0}

    for station, female, male, total, derivation, source_row, flags, metadata in rows:
        subject = entity_iri(station)
        metrics = [
            ("jobCount", vocab.JOB_COUNT, total, derivation),
            ("femaleJobCount", vocab.FEMALE_JOB_COUNT, female, "SOURCE_VALUE"),
            ("maleJobCount", vocab.MALE_JOB_COUNT, male, "SOURCE_VALUE"),
        ]
        for name, predicate, value, mode in metrics:
            if value is None:
                continue
            semantic.add(triple(subject, predicate, int(value), object_is_iri=False))
            counts[name + "_triples"] = counts.get(name + "_triples", 0) + 1
            assertion = _aid(station, name, source_row)
            provenance.add(triple(assertion, vocab.TYPE, vocab.CANONICAL_ASSERTION))
            provenance.add(triple(assertion, vocab.ASSERTION_ID, assertion.rsplit("/", 1)[-1], object_is_iri=False))
            provenance.add(triple(assertion, vocab.SOURCE_NAME, SOURCE_NAME, object_is_iri=False))
            provenance.add(triple(assertion, vocab.EXTRACTION_METHOD, "derived_registry_metric_v14_5r" if name == "jobCount" else "direct_registry_metric_v14_5r", object_is_iri=False))
            provenance.add(triple(assertion, vocab.SOURCE_TEXT, f"ВИЭ+ row {source_row}; {name}={value}", object_is_iri=False))
            provenance.add(triple(assertion, vocab.METADATA_JSON, json.dumps({"station_entity_id": station, "metric": name, "value": value, "source_row": source_row, "derivation": mode, "quality_flags": flags or [], "workforce_metadata": metadata or {}}, ensure_ascii=False, sort_keys=True), object_is_iri=False))
            counts["provenance_assertions"] += 1

    SEMANTIC_PATH.write_text("\n".join(sorted(semantic)) + ("\n" if semantic else ""), encoding="utf-8")
    PROVENANCE_PATH.write_text("\n".join(sorted(provenance)) + ("\n" if provenance else ""), encoding="utf-8")
    counts["semantic_triples_after"] = len(semantic)
    counts["provenance_triples_after"] = len(provenance)
    return counts


if __name__ == "__main__":
    print(json.dumps(augment(), ensure_ascii=False, indent=2))
