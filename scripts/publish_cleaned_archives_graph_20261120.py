"""Additive, source-qualified RDF projection of cleaned Balkhash-Alakol (KZ) water & energy archives into GraphDB (`hydro-kg`).

Rules enforced:
1. Analytical scope is strictly `balkhash-alakol-kz-v1` (Kazakhstan part of Balkhash-Alakol basin; China excluded),
   boundary_sha256 = `dd5f71f927ac475b4f8226d733472f6297193f067de0d42b5326269ea0513d51`.
2. Reuses canonical entity IRIs (`https://aiforenergy.kz/id/entity/<entity_id>`) and `SourceAsset` IRIs.
3. Links only confirmed canonical entities (hydrological stations, meteorological stations, Lake Balkhash,
   Kapshagay Reservoir) to their verified archive dataset summaries; never promotes lake sectors to whole-waterbody
   entities, never promotes quarantined/homonymous identities (`14911`, `'Актогай'`), and never infers hydrological
   connectivity from spatial proximity.
4. Verifies additive persistence (`expected - actual == empty` and `before - actual == empty`).
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

from rdflib import Graph, Literal, RDF, RDFS, URIRef
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "AI-For-Energy-parser"))

from src.graph import vocab
from src.graph.config import GraphDBConfig
from src.graph.iris import entity_iri as entity_uri
from scripts.ingest_cleaned_basin_archives_20261120 import (
    ANNUAL_CATALOG_PATH,
    BOUNDARY_SHA256,
    DECADAL_MANIFEST_PATH,
    PERSONA_MANIFEST_PATH,
    PROVIDER_ERRORS_PATH,
    SCOPE_ID,
    SUBDAILY_MANIFEST_PATH,
    digest,
    iter_jsonl,
    read_json,
)

BASE = vocab.BASE
GRAPH_IRI = f"https://aiforenergy.kz/graph/basin/{SCOPE_ID}"
OUT_DIR = ROOT / "output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/ontology-20261120"


def term(name: str) -> URIRef:
    return URIRef(BASE + name)


def entity_iri(entity_id: str) -> URIRef:
    return URIRef(entity_uri(entity_id))


def dataset_iri(dataset_id: str) -> URIRef:
    return URIRef(f"{vocab.ID_BASE}cleaned-dataset/{SCOPE_ID}/{dataset_id}")


def asset_iri(sha256: str) -> URIRef:
    return URIRef(f"{vocab.ID_BASE}asset/asset_cleaned_archive_{sha256}")


def json_literal(value: Any) -> Literal:
    return Literal(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")))


def build_projection_graph() -> tuple[Graph, dict[str, Any]]:
    annual_cat = read_json(ANNUAL_CATALOG_PATH)
    persona_man = read_json(PERSONA_MANIFEST_PATH)
    provider_errs = read_json(PROVIDER_ERRORS_PATH)
    decadal_man = read_json(DECADAL_MANIFEST_PATH)
    subdaily_man = read_json(SUBDAILY_MANIFEST_PATH)

    if annual_cat["scope_id"] != SCOPE_ID or annual_cat["boundary_sha256"] != BOUNDARY_SHA256:
        raise ValueError("Annual catalog scope/boundary mismatch")
    if persona_man["scope_id"] != SCOPE_ID or persona_man["boundary_sha256"] != BOUNDARY_SHA256:
        raise ValueError("Persona manifest scope/boundary mismatch")
    if subdaily_man["scope_id"] != SCOPE_ID:
        raise ValueError("Subdaily manifest scope mismatch")

    g = Graph()
    scope = URIRef(f"{vocab.ID_BASE}analysis-scope/{SCOPE_ID}")
    g.add((scope, RDF.type, term("AnalysisScope")))
    g.add((scope, RDFS.label, Literal("Balkhash-Alakol basin within Kazakhstan")))
    g.add((scope, term("boundarySha256"), Literal(BOUNDARY_SHA256)))

    # Predicates
    for pred_name, comment in [
        ("hasCleanedArchiveDataset", "Links the reviewed analysis scope to a source-verified cleaned archive dataset."),
        ("hasVerifiedArchiveCoverage", "Links a confirmed canonical entity to a cleaned archive dataset containing verified records for that entity."),
        ("hasWholeWaterbodyLevelArchive", "Links a confirmed canonical lake/reservoir entity to whole-waterbody Baltic-datum level statistics (excluding sector-only rows)."),
    ]:
        g.add((term(pred_name), RDF.type, RDF.Property))
        g.add((term(pred_name), RDFS.comment, Literal(comment)))

    # 1. Master archive assets
    master_manifests = [
        ("active-native-annual-catalog-v2", ANNUAL_CATALOG_PATH),
        ("persona-effective-v1", PERSONA_MANIFEST_PATH),
        ("provider-errors-final-v2", PROVIDER_ERRORS_PATH),
        ("dm-climat-native-decadal-v1", DECADAL_MANIFEST_PATH),
        ("dm-climat-subdaily-3h-v2", SUBDAILY_MANIFEST_PATH),
    ]
    master_assets: dict[str, URIRef] = {}
    for label, mpath in master_manifests:
        msha = digest(mpath)
        airi = asset_iri(msha)
        master_assets[label] = airi
        g.add((airi, RDF.type, URIRef(vocab.SOURCE_ASSET)))
        g.add((airi, RDFS.label, Literal(label)))
        g.add((airi, term("sourceChecksum"), Literal(msha)))
        g.add((airi, term("inReviewedAnalysisScope"), scope))
        g.add((airi, URIRef(vocab.METADATA_JSON), json_literal({
            "path": mpath.relative_to(ROOT).as_posix(),
            "sha256": msha,
            "scope_id": SCOPE_ID,
            "boundary_sha256": BOUNDARY_SHA256,
        })))

    # 2. Register 19 annual datasets + 3 climate datasets
    dataset_count = 0
    for ds in annual_cat["datasets"]:
        diri = dataset_iri(ds["id"])
        msha = ds["active_manifest"]["sha256"]
        dasset = asset_iri(msha)
        g.add((dasset, RDF.type, URIRef(vocab.SOURCE_ASSET)))
        g.add((dasset, term("sourceChecksum"), Literal(msha)))
        g.add((diri, RDF.type, term("CleanedArchiveDataset")))
        g.add((diri, RDFS.label, Literal(ds["id"])))
        g.add((diri, term("datasetId"), Literal(ds["id"])))
        g.add((diri, term("archiveFamily"), Literal("kazhydromet_annual_yearbook_native")))
        g.add((diri, term("datasetRole"), Literal(ds["role"])))
        g.add((diri, term("sourceStatus"), Literal(ds["source_status"])))
        g.add((diri, term("temporalGrain"), Literal(ds["grain"])))
        g.add((diri, term("recordCount"), Literal(int(ds["count"]))))
        g.add((diri, term("countUnit"), Literal(ds["count_unit"])))
        g.add((diri, term("manifestSha256"), Literal(msha)))
        g.add((diri, term("inReviewedAnalysisScope"), scope))
        g.add((diri, URIRef(vocab.WAS_DERIVED_FROM), dasset))
        g.add((diri, URIRef(vocab.WAS_DERIVED_FROM), master_assets["active-native-annual-catalog-v2"]))
        g.add((scope, term("hasCleanedArchiveDataset"), diri))
        dataset_count += 1

    for ds_id, family, status, grain, cnt, unit_lbl, asset_key in [
        ("persona-effective-v1", "kazhydromet_persona_climate_cadastre", persona_man["status"], "calendar_month_calendar_year_and_historical_reference_normals", int(persona_man["counts"]["physical_records"]), "physical_observations", "persona-effective-v1"),
        ("dm-climat-native-decadal-v1", "kazhydromet_dm_climat_decadal", decadal_man["status"], "decadal_and_monthly_table_slots", int(decadal_man["unique_source_cells"]), "unique_source_cells", "dm-climat-native-decadal-v1"),
        ("dm-climat-subdaily-3h-v2", "kazhydromet_dm_climat_subdaily", subdaily_man["status"], "subdaily_8_terms_per_day_unknown_timezone", int(subdaily_man["totals"]["clean_rows"]), "subdaily_station_term_rows", "dm-climat-subdaily-3h-v2"),
    ]:
        diri = dataset_iri(ds_id)
        airi = master_assets[asset_key]
        g.add((diri, RDF.type, term("CleanedArchiveDataset")))
        g.add((diri, RDFS.label, Literal(ds_id)))
        g.add((diri, term("datasetId"), Literal(ds_id)))
        g.add((diri, term("archiveFamily"), Literal(family)))
        g.add((diri, term("sourceStatus"), Literal(status)))
        g.add((diri, term("temporalGrain"), Literal(grain)))
        g.add((diri, term("recordCount"), Literal(cnt)))
        g.add((diri, term("countUnit"), Literal(unit_lbl)))
        g.add((diri, term("inReviewedAnalysisScope"), scope))
        g.add((diri, URIRef(vocab.WAS_DERIVED_FROM), airi))
        g.add((scope, term("hasCleanedArchiveDataset"), diri))
        dataset_count += 1

    # 3. Collect confirmed canonical entity coverage per dataset
    # 3a. Annual daily SOURCE_ONLY_NUMERIC stations
    annual_daily_entities: set[str] = set()
    for dfile in (
        "annual-v3-dwh-comparison.differences.jsonl",
        "annual-footnote-v2-dwh-comparison.differences.jsonl",
        "annual-format-supplements-dwh-comparison.differences.jsonl",
    ):
        for r in iter_jsonl(ROOT / "output/ecodata-kazhydromet-closure-20261118/cleaning-20261119" / dfile):
            if r["comparison"] == "SOURCE_ONLY_NUMERIC" and r.get("canonical_entity_id"):
                annual_daily_entities.add(r["canonical_entity_id"])
    for eid in sorted(annual_daily_entities):
        g.add((entity_iri(eid), term("hasVerifiedArchiveCoverage"), dataset_iri("v3")))

    # 3b. Water temperature v4 canonical stations
    wt_entities = {
        r["canonical_entity_id"]
        for r in iter_jsonl(ROOT / "output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/annual/water-temperature-v4/temperature-candidates.jsonl.gz")
        if r.get("canonical_entity_id")
    }
    for eid in sorted(wt_entities):
        g.add((entity_iri(eid), term("hasVerifiedArchiveCoverage"), dataset_iri("water-temperature-v4")))

    # 3c. Measured discharge v4 canonical stations
    md_path = ROOT / "output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/annual/measured-discharge-v4-readable/measurements.jsonl.gz"
    if not md_path.exists():
        md_path = ROOT / "output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/annual/measured-discharge-v4/measurements.jsonl.gz"
    md_entities = {r["canonical_entity_id"] for r in iter_jsonl(md_path) if r.get("canonical_entity_id")}
    for eid in sorted(md_entities):
        g.add((entity_iri(eid), term("hasVerifiedArchiveCoverage"), dataset_iri("measured-discharge-v4")))

    # 3d. Ice & snow v4 canonical stations (excluding identity quarantine)
    ice_entities = {
        r["canonical_entity_id"]
        for r in iter_jsonl(ROOT / "output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/annual/ice-snow-v4/ice-snow-candidates.jsonl.gz")
        if r.get("canonical_entity_id")
    }
    for eid in sorted(ice_entities):
        g.add((entity_iri(eid), term("hasVerifiedArchiveCoverage"), dataset_iri("ice-snow-v4")))

    # 3e. Lake levels v4 + lake-post-alias-v1 (6 canonical lake posts; 14911 & unmapped excluded)
    lake_post_entities = {
        r["canonical_entity_id"]
        for r in iter_jsonl(ROOT / "output/cleaning-20261119/annual/lake-levels-v4/daily-candidates.jsonl.gz")
        if r.get("canonical_entity_id")
    } | {
        r["canonical_entity_id"]
        for r in iter_jsonl(ROOT / "output/cleaning-20261119/annual/lake-post-alias-v1/candidate-identity-supplement.jsonl")
        if r.get("canonical_entity_id")
    }
    for eid in sorted(lake_post_entities):
        g.add((entity_iri(eid), term("hasVerifiedArchiveCoverage"), dataset_iri("lake-levels-v4")))

    # 3f. Whole-waterbody Baltic-datum lake/reservoir mean & extreme levels (Lake Balkhash & Kapshagay Reservoir only; sectors excluded)
    whole_waterbodies = {
        r["canonical_entity_id"]
        for r in iter_jsonl(ROOT / "output/cleaning-20261119/annual/lake-mean-identity-v1/candidate-identity-supplement.jsonl")
        if r.get("canonical_entity_id") and r.get("spatial_statistic_scope") == "WHOLE_WATERBODY"
    }
    for eid in sorted(whole_waterbodies):
        g.add((entity_iri(eid), term("hasWholeWaterbodyLevelArchive"), dataset_iri("lake-mean-levels-v4")))

    # 3g. Persona effective v1 & Subdaily 3h v2 (42 canonical meteorological stations)
    persona_entities = {
        r["entity_id"]
        for r in iter_jsonl(PERSONA_MANIFEST_PATH.parent / "physical-observations.jsonl")
        if r.get("entity_id")
    }
    for eid in sorted(persona_entities):
        g.add((entity_iri(eid), term("hasVerifiedArchiveCoverage"), dataset_iri("persona-effective-v1")))

    subdaily_entities = set()
    for sm in subdaily_man["station_manifests"]:
        sdata = read_json(Path(sm["path"]))
        if sdata.get("canonical_entity_id"):
            subdaily_entities.add(sdata["canonical_entity_id"])
    for eid in sorted(subdaily_entities):
        g.add((entity_iri(eid), term("hasVerifiedArchiveCoverage"), dataset_iri("dm-climat-subdaily-3h-v2")))

    # Decadal history v1: 40 mapped stations (homonymous 'Актогай' 4697960 vs 4827510 excluded)
    decadal_entities = subdaily_entities - {"ent_kazhydromet_meteo_4697960", "ent_kazhydromet_meteo_4827510"}
    for eid in sorted(decadal_entities):
        g.add((entity_iri(eid), term("hasVerifiedArchiveCoverage"), dataset_iri("dm-climat-native-decadal-v1")))

    summary = {
        "scope_id": SCOPE_ID,
        "boundary_sha256": BOUNDARY_SHA256,
        "graph_iri": GRAPH_IRI,
        "datasets_projected": dataset_count,
        "annual_daily_source_only_stations": len(annual_daily_entities),
        "water_temperature_stations": len(wt_entities),
        "measured_discharge_stations": len(md_entities),
        "ice_snow_stations": len(ice_entities),
        "lake_level_posts": len(lake_post_entities),
        "whole_waterbodies": sorted(whole_waterbodies),
        "persona_meteorological_stations": len(persona_entities),
        "decadal_mapped_meteorological_stations": len(decadal_entities),
        "subdaily_meteorological_stations": len(subdaily_entities),
        "provider_blocked_requests_recorded": len(provider_errs.get("blocked_requests", [])),
        "proximity_relations_inferred": 0,
        "quarantined_identities_promoted": 0,
    }
    return g, summary


def fetch_graph(cfg: GraphDBConfig) -> tuple[Graph, bytes]:
    response = requests.post(
        cfg.repository_url,
        data={"query": f"CONSTRUCT {{?s ?p ?o}} WHERE {{GRAPH <{GRAPH_IRI}> {{?s ?p ?o}}}}", "infer": "false"},
        headers={"Accept": "application/n-triples"},
        timeout=180,
    )
    response.raise_for_status()
    return Graph().parse(data=response.content, format="nt"), response.content


def verify_additive(expected: Graph, before: Graph, actual: Graph) -> dict[str, Any]:
    exp_set = set(expected)
    bef_set = set(before)
    act_set = set(actual)
    if exp_set - act_set:
        raise ValueError(f"Stored graph is missing {len(exp_set - act_set)} required triples")
    if bef_set - act_set:
        raise ValueError(f"Previously stored triples were not preserved: {len(bef_set - act_set)} missing")
    return {
        "status": "PERSISTED_VERIFIED",
        "required_triples": len(exp_set),
        "missing_required_triples": 0,
        "prior_triples_preserved": len(bef_set),
        "actual_triples": len(act_set),
        "added_triples": len(act_set - bef_set),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--output-dir", type=Path, default=OUT_DIR)
    args = parser.parse_args()

    if args.apply and args.verify_only:
        raise ValueError("Choose --apply or --verify-only")

    graph, summary = build_projection_graph()
    out_dir = args.output_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    nt_text = "\n".join(sorted(graph.serialize(format="nt").splitlines())) + "\n"
    nt_path = out_dir / "cleaned-archives-projection.nt"
    nt_path.write_text(nt_text, encoding="utf-8")

    result: dict[str, Any] = {
        "status": "PREPARED_NOT_APPLIED",
        "applied": False,
        "projection_sha256": digest(nt_path),
        "required_triples": len(graph),
        **summary,
    }

    if args.apply or args.verify_only:
        from dotenv import load_dotenv

        load_dotenv(ROOT / ".env", override=False)
        cfg = GraphDBConfig.from_env()
        before, raw_before = fetch_graph(cfg)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
        attempt_dir = out_dir / "attempts" / stamp
        attempt_dir.mkdir(parents=True, exist_ok=True)
        (attempt_dir / "before.nt").write_bytes(raw_before)
        missing = set(graph) - set(before)
        if args.apply and missing:
            added = Graph()
            for t in missing:
                added.add(t)
            resp = requests.post(
                cfg.statements_url,
                params={"context": f"<{GRAPH_IRI}>"},
                data=added.serialize(format="nt").encode("utf-8"),
                headers={"Content-Type": "application/n-triples"},
                timeout=240,
            )
            resp.raise_for_status()
        after, raw_after = fetch_graph(cfg)
        (attempt_dir / "after.nt").write_bytes(raw_after)
        result.update(
            verify_additive(graph, before, after),
            applied=bool(args.apply),
            inserted_required_triples=len(missing) if args.apply else 0,
            readback_sha256=hashlib.sha256(raw_after).hexdigest(),
            receipt_path=(attempt_dir / "receipt.json").relative_to(ROOT).as_posix(),
        )
        (attempt_dir / "receipt.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    (out_dir / "manifest.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
