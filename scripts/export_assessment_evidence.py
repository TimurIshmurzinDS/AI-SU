"""Export bounded live HPP evidence, normalized quantities and dependency graph.

Run from the repository: .venv/Scripts/python.exe scripts/export_assessment_evidence.py
Outputs are derived snapshots, not replacement source data or causal estimates.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def atomic_json(path: Path, payload: dict | list) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False)+'\n').encode('utf-8')
    descriptor, temporary = tempfile.mkstemp(prefix=path.name+'.', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'wb') as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return {'file':path.name, 'bytes':len(data), 'sha256':hashlib.sha256(data).hexdigest()}


def build_graph(dossiers: list[dict]) -> dict:
    nodes, edges = {}, set()

    def node(kind, identity, **metadata):
        key = f'{kind}:{identity}'
        nodes[key] = {**nodes.get(key, {}), 'id':key, 'kind':kind, 'source_id':identity, **metadata}
        return key

    def edge(source, target, kind):
        edges.add((source, target, kind))

    for dossier in dossiers:
        for entity in ([dossier['entity']] if dossier.get('entity') else []) + dossier.get('related_entities', []):
            node('entity', entity['entity_id'], label=entity.get('canonical_name'), entity_type=entity.get('entity_type'))
        for source in dossier.get('sources', []):
            node('asset', source['asset_id'], metadata=source)
        for relation in dossier.get('relations', []):
            assertion = node('relation', relation['id'], predicate=relation['predicate'],
                evidence_type=relation.get('evidence_type'), verification_status=relation.get('verification_status'),
                provenance=relation.get('provenance'), causal_inference_allowed=False)
            edge(assertion, node('entity', relation['subject_id']), 'SUBJECT')
            edge(assertion, node('entity', relation['object_id']), 'OBJECT')
            if relation.get('via_entity_id'):
                edge(assertion, node('entity', relation['via_entity_id']), 'VIA_ENTITY')
            for dependency in relation.get('depends_on', []):
                edge(assertion, f'relation:{dependency}', 'DEPENDS_ON')
        superseded_ids={r['evidence_id'] for r in dossier.get('superseded_records',[])}
        for record in dossier.get('records', [])+dossier.get('superseded_records',[]):
            observation = node('record', record['evidence_id'], metric=record['metric'])
            superseded=record['evidence_id'] in superseded_ids
            if superseded: nodes[observation]['attribution_superseded']=True
            edge(observation, node('entity', record['entity_id']), 'ORIGINAL_ATTRIBUTION' if superseded else 'DESCRIBES_ENTITY')
            review=record.get('attribution_review') or {}
            if review.get('original_evidence_id') and not superseded:
                edge(observation, f"record:{review['original_evidence_id']}", 'CORRECTS_ATTRIBUTION_OF')
                for proof in (review.get('evidence') or {}).get('source_proof',[]):
                    if proof.get('source_id'): edge(observation,f"asset:{proof['source_id']}",'ATTRIBUTION_SOURCE')
            for reference in record.get('provenance', []):
                asset = reference.get('asset_id') or reference.get('source_asset_id')
                if asset:
                    edge(observation, f'asset:{asset}', 'SOURCE_ASSET')
                elif reference.get('source_name'):
                    source_id = reference['source_name']
                    edge(observation, node('source_registry', source_id), 'SOURCE_REGISTRY')
    unresolved = sorted({target for _, target, _ in edges if target not in nodes})
    return {'schema_version':'assessment-dependencies-v1', 'causal_inference_allowed':False,
            'interpretation':'Evidence attribution and assertion dependencies, not a causal graph.',
            'nodes':[nodes[k] for k in sorted(nodes)],
            'edges':[{'from':a,'to':b,'type':kind} for a,b,kind in sorted(edges)],
            'unresolved_node_ids':unresolved}


def export(output: Path, acceptance: Path) -> dict:
    from backend.analytics.assessment_evidence import assessment_inventory, entity_evidence
    from backend.analytics.energy_units import normalization_audit
    from backend.analytics.national_context import national_context

    started = datetime.now(timezone.utc).isoformat()
    inventory = assessment_inventory()
    entities = inventory.get('entities', [])
    dossiers, failures = [], []
    for entity in entities:
        identity = entity['entity_id']
        try:
            dossier = entity_evidence(identity)
        except Exception as exc:
            # Exception type is diagnostic; connection strings/errors may contain secrets.
            failures.append({'entity_id':identity, 'error_type':type(exc).__name__})
            dossier = {'entity':entity, 'status':'unavailable', 'records':[], 'relations':[],
                       'sources':[], 'coverage':{}, 'gaps':[{'code':'EXPORT_DOSSIER_FAILED'}]}
        dossiers.append(dossier)
    normalization = normalization_audit()
    national = national_context()
    graph = build_graph(dossiers)
    artifacts = [atomic_json(output/name, payload) for name,payload in (
        ('inventory.json', inventory), ('dossiers.json', dossiers),
        ('normalization.json', normalization), ('national-context.json', national),
        ('dependency-graph.json', graph),
    )]
    records = {r['evidence_id']:r for dossier in dossiers for r in dossier.get('records', [])}
    normalized = [r for r in records.values() if (r.get('normalized_quantity') or {}).get('status')=='CONVERTED']
    statuses = dict(Counter(d.get('status','unknown') for d in dossiers))
    dossier_manifest = [{
        'entity_id':d.get('entity',{}).get('entity_id') if d.get('entity') else entities[i]['entity_id'],
        'status':d.get('status'), 'counts':d.get('coverage',{}).get('counts',{}),
        'truncated':d.get('coverage',{}).get('truncated',[]),
        'unavailable_sections':d.get('coverage',{}).get('unavailable_sections',[]),
        'gap_codes':sorted({g['code'] for g in d.get('gaps',[])})}
        for i,d in enumerate(dossiers)]
    summary = {
        'schema_version':'assessment-export-v1', 'started_at':started,
        'completed_at':datetime.now(timezone.utc).isoformat(),
        'causal_inference_allowed':False,
        'status':'complete' if inventory.get('status')=='ok' and all(d.get('status')=='ok' for d in dossiers)
            and not failures and not graph['unresolved_node_ids'] and normalization.get('status')=='ok' and national.get('status')=='ok' else 'partial',
        'snapshot_consistency':'Sequential bounded live reads; not a database point-in-time snapshot.',
        'input_entity_ids':[e['entity_id'] for e in entities],
        'counts':{
            'listed_hydropower_entities':len(entities), 'exported_dossiers':len(dossiers),
            'unique_records':len(records), 'records_by_metric':dict(Counter(r['metric'] for r in records.values())),
            'normalized_energy_records':sum(r['normalized_quantity']['unit']=='MWh' for r in normalized),
            'normalized_power_records':sum(r['normalized_quantity']['unit']=='MW' for r in normalized),
            'unit_unspecified_energy_records':sum(r['metric'] in ('generation_annual','generation_quarterly') and (r.get('normalized_quantity') or {}).get('status')=='UNIT_UNSPECIFIED' for r in records.values()),
            'reference_scale_records':sum('reference_scale_normalization' in r for r in records.values()),
            'graph_nodes':len(graph['nodes']), 'graph_edges':len(graph['edges']),
            'unresolved_graph_nodes':len(graph['unresolved_node_ids']),
            'national_context_observations':len(national.get('observations',[])),
        },
        'dossier_statuses':statuses, 'inventory_counts':inventory.get('counts',{}),
        'inventory_coverage':inventory.get('coverage',{}),
        'normalization_status':normalization.get('status'), 'national_context_status':national.get('status'),
        'failures':failures, 'artifacts':artifacts,
        'limitations':['Only listed canonical HPP IDs are exported; no name/proximity joins.',
            'Dossier records retain source units; inferred reference-scale correction is not physical conversion.',
            'Empty observations, missing dates and unknown units are not zero or causal effects.',
            'National context is not plant-level impact evidence.'],
    }
    manifest = {**summary, 'dossiers':dossier_manifest}
    manifest_file = atomic_json(output/'manifest.json', manifest)
    acceptance_summary = {**summary, 'manifest':manifest_file,
        'dossiers_with_truncation':[d['entity_id'] for d in dossier_manifest if d['truncated']],
        'dossiers_with_unavailable_sections':[d['entity_id'] for d in dossier_manifest if d['unavailable_sections']]}
    atomic_json(acceptance, acceptance_summary)
    return acceptance_summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT/'output/assessment-evidence')
    parser.add_argument('--acceptance', type=Path, default=ROOT/'docs/reports/2026-11-04-assessment-acceptance.json')
    args = parser.parse_args()
    summary = export(args.output.resolve(), args.acceptance.resolve())
    print(json.dumps({key:summary[key] for key in ('status','counts','dossier_statuses','failures')}, ensure_ascii=False, indent=2))
    return 0 if summary['status']=='complete' else 2


if __name__=='__main__':
    raise SystemExit(main())
