"""Apply reviewed identity repairs to an isolated immutable cleaning supplement."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.normalize_persona_closure import (DEST, canonical_bytes, header_paths, identity_context,
    name_key, period_metadata, physical_spec, reconcile_physical, sha, typed_cell)


def validate_candidate(p, names, stations):
    code = p['station_id']
    if names.get(name_key(p['source_station_name'])) != {code}:
        raise ValueError('Identity is not globally unique exact provider name')
    station = stations.get(code, {})
    if p['entity_id'] != station.get('canonical_entity_id') or p['coordinates'] != station.get('coordinates'):
        raise ValueError('Reviewed identity/coordinates mismatch')


def run():
    proposal_path = DEST.parent / 'persona-identity-proposal.json'
    proposal = json.loads(proposal_path.read_text(encoding='utf8'))
    scope, stations, names, _, _ = identity_context()
    assert proposal['boundary_sha256'] == scope['boundary_sha256']
    assert proposal['baseline_manifest_sha256'] == sha(DEST / 'manifest.json')
    for proof in proposal['identity_proofs'] + [proposal['persona_station_lists_proof'], proposal['quarantine_proof']]:
        assert sha(ROOT / proof['path']) == proof['sha256']
    baseline = [json.loads(l) for l in (DEST / 'physical-observations.jsonl').open(encoding='utf8')]
    baseline_keys = {r['key']: r for r in baseline}
    quarantine = {(r['source_path'], r['row_index']): r for r in
                  (json.loads(l) for l in (DEST / 'quarantine.jsonl').open(encoding='utf8'))}
    seen = set(); raw_cache = {}; candidates = []; counts = Counter()
    destination = DEST.parent / 'persona-identity-supplement-v1'
    with tempfile.TemporaryDirectory(dir=DEST.parent, prefix='persona-identity-') as tmp:
        temp = Path(tmp)
        with (temp / 'cells.jsonl').open('wb') as out:
            for p in proposal['proposals']:
                validate_candidate(p, names, stations)
                loc = (p['source_path'], p['row_index'])
                assert loc not in seen; seen.add(loc)
                q = quarantine[loc]; assert q['reason'] == 'UNRESOLVED_SOURCE_NAME'
                if p['source_path'] not in raw_cache:
                    path = ROOT / p['source_path']; assert sha(path) == p['source_sha256']
                    raw_cache[p['source_path']] = json.loads(path.read_text(encoding='utf8'))
                raw = raw_cache[p['source_path']]; row = raw['rows'][p['row_index']]
                assert row == q['raw_row'] and row[0] == p['source_station_name']
                assert raw['source_inputs'] == p['source_inputs']
                table = Path(p['source_path']).name.split('-')[0]
                headers = header_paths(raw['header_html']); assert len(row) == len(headers)
                period = period_metadata(table, raw['source_inputs'])
                for i, value in enumerate(row[1:], 1):
                    cell = {**typed_cell(value, headers[i]), 'station_id': p['station_id'],
                        'entity_id': p['entity_id'], 'scope_id': scope['scope_id'], 'table_id': table,
                        'source_header': headers[i], 'source_path': p['source_path'],
                        'source_sha256': p['source_sha256'], 'row_index': p['row_index'], 'column_index': i,
                        'period': period, 'source_inputs': raw['source_inputs'], 'loader_eligible': False,
                        'observation_date': None, 'identity_basis': p['basis'],
                        'identity_proposal_sha256': sha(proposal_path), 'row_context': [],
                        'completeness': 'NOT_ESTABLISHED_BY_SOURCE_TABLE_VALUE'}
                    out.write(canonical_bytes(cell) + b'\n'); counts['recovered_cells'] += 1
                    spec = physical_spec(table, headers[i], i)
                    if spec and (cell['missing'] or cell['value_numeric'] is not None):
                        record = {**cell, **spec, 'domain': 'meteorology_period_statistics'}
                        record['key'] = hashlib.sha256(canonical_bytes([p['station_id'], spec['parameter_id'], period, spec['aggregation_period']])).hexdigest()
                        if spec['unit'] == 'mm' and record['value_numeric'] is not None and record['value_numeric'] < 0:
                            counts['negative_precipitation_excluded'] += 1
                        else: candidates.append(record)
                counts['recovered_rows'] += 1
        clean, conflicts = reconcile_physical(candidates)
        extra = []; duplicate_proofs = []; conflict_keys = {r['key'] for r in conflicts}
        for r in clean:
            old = baseline_keys.get(r['key'])
            if old:
                if (r['value_numeric'], r['missing'], r['unit']) != (old['value_numeric'], old['missing'], old['unit']):
                    conflict_keys.add(r['key']); conflicts.extend([old, r])
                else: duplicate_proofs.append(r)
            else: r['loader_eligible'] = True; extra.append(r)
        extra = [r for r in extra if r['key'] not in conflict_keys]
        with (temp / 'physical-observations.jsonl').open('wb') as f:
            for r in extra: f.write(canonical_bytes(r) + b'\n')
        (temp / 'duplicate-source-proofs.json').write_bytes(canonical_bytes(duplicate_proofs))
        (temp / 'conflicts.json').write_bytes(canonical_bytes(conflicts))
        counts.update({'physical_candidates': len(candidates), 'physical_additional_unique': len(extra),
                       'physical_baseline_duplicates': len(duplicate_proofs), 'physical_conflict_keys': len(conflict_keys)})
        alignment = json.loads((DEST.parent / 'persona-alignment-qa-v1/verification.json').read_text(encoding='utf8'))
        base = json.loads((DEST / 'manifest.json').read_text(encoding='utf8'))['counts']
        aggregates = {'raw_rows': base['raw_rows'], 'resolved_rows': base['matched_rows'] + alignment['counts']['aligned_identity_GLOBALLY_UNIQUE_REVIEWED_PROVIDER_NAME'] + len(seen),
            'source_cells': base['cells'] + alignment['counts']['recovered_source_cells'] + counts['recovered_cells'],
            'physical_unique_eligible': len(baseline_keys) + len(extra) - len(conflict_keys & baseline_keys.keys()),
            'outside_reviewed_scope_or_identity': base['quarantine_OUTSIDE_REVIEWED_BASIN_OR_UNREVIEWED_IDENTITY'] + alignment['counts']['aligned_identity_OUTSIDE_REVIEWED_BASIN_OR_UNREVIEWED_IDENTITY'],
            'ambiguous_rows': base['quarantine_AMBIGUOUS_SOURCE_NAME'] + alignment['counts']['aligned_identity_AMBIGUOUS_SOURCE_NAME'],
            'unresolved_rows': base['quarantine_UNRESOLVED_SOURCE_NAME'] + alignment['counts']['aligned_identity_UNRESOLVED_SOURCE_NAME'] - len(seen)}
        assert aggregates['raw_rows'] == sum(aggregates[k] for k in ('resolved_rows','outside_reviewed_scope_or_identity','ambiguous_rows','unresolved_rows'))
        manifest = {'status': 'VERIFIED_CLEANING_ONLY', 'no_dwh_or_kg_writes': True,
            'proposal_sha256': sha(proposal_path), 'baseline_manifest_sha256': sha(DEST / 'manifest.json'),
            'script_sha256': sha(__file__), 'counts': dict(counts), 'aggregate_counts': aggregates,
            'exclude_conflict_keys_from_combined_view': sorted(conflict_keys),
            'artifacts': [{'name': p.name, 'sha256': sha(p)} for p in sorted(temp.iterdir())],
            'limitations': ['No new stations. Historical region mismatch repaired by exact globally unique source identity.',
                           'Unchanged baseline; supplements must be combined with explicit duplicate/conflict rules.',
                           'Source cells are not all physical observations; empty responses do not prove absence.']}
        (temp / 'manifest.json').write_bytes(canonical_bytes(manifest))
        replay = destination.exists()
        if replay:
            assert {p.name: sha(p) for p in temp.iterdir()} == {p.name: sha(p) for p in destination.iterdir()}
        else: os.rename(temp, destination)
    print(json.dumps({'path': str(destination), 'replay': replay, 'counts': dict(counts), 'aggregate_counts': aggregates, 'sha256': sha(destination / 'manifest.json')}))


if __name__ == '__main__': run()
