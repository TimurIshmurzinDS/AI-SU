"""Read-back QA and separate, narrow 05_1 header repair. No DWH/KG writes."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import os

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bs4 import BeautifulSoup
from scripts.normalize_persona_closure import (
    DEST, canonical_bytes, header_paths, identity_context, physical_spec,
    resolve_station, sha, typed_cell,
)


def align_wind_header(table, html, row_width):
    """Accept only the observed 18-versus-16 parent span defect; retain all leaves."""
    rows = BeautifulSoup(html, 'html.parser').select('thead > tr')
    if table != '05_1' or row_width != 19 or len(rows) != 3:
        raise ValueError('Not the reviewed wind-header defect')
    cells = [r.find_all(['th', 'td'], recursive=False) for r in rows]
    spans = [[(int(c.get('colspan', 1)), int(c.get('rowspan', 1))) for c in row] for row in cells]
    if spans != [[(1, 3), (2, 1), (18, 1)], [(1, 2), (1, 2)] + [(2, 1)] * 8, [(1, 1)] * 16]:
        raise ValueError('Unreviewed header structure')
    paths = header_paths(html)
    if len(paths) != 21 or paths[19:] != [[paths[3][0]]] * 2:
        raise ValueError('Unexpected leaf alignment')
    text = lambda c: ' '.join(c.get_text(' ', strip=True).split())
    # Preserve repeated symbols: north direction C and speed C occupy different levels.
    return paths[:3] + [[text(cells[0][2]), text(cells[1][2 + i // 2]), text(cells[2][i])]
                        for i in range(16)]


def run():
    manifest = json.loads((DEST / 'manifest.json').read_text(encoding='utf8'))
    for artifact in manifest['artifacts']:
        assert sha(DEST / artifact['name']) == artifact['sha256'], artifact['name']
    scope, stations, names, regions, identities = identity_context()
    schemas = json.loads((DEST / 'schemas.json').read_text(encoding='utf8'))
    sources = {}
    def raw(path):
        if path not in sources:
            source = ROOT / path
            proof = json.loads(source.with_name(source.name + '.proof.json').read_text(encoding='utf8'))
            assert sha(source) == proof['sha256']
            sources[path] = json.loads(source.read_text(encoding='utf8'))
            assert sources[path]['source_inputs'] == proof['requested_inputs']
        return sources[path]
    counts = Counter(); physical_tables = Counter(); keys = set()
    with (DEST / 'physical-observations.jsonl').open(encoding='utf8') as f:
        for line in f:
            r = json.loads(line)
            assert r['key'] not in keys
            keys.add(r['key'])
            assert r['entity_id'] == stations[r['station_id']]['canonical_entity_id']
            assert r['scope_id'] == scope['scope_id'] and r['observation_date'] is None
            assert r['loader_eligible'] and not r['row_context']
            spec = physical_spec(r['table_id'], r['source_header'], r['column_index'])
            assert spec and all(r[k] == v for k, v in spec.items())
            expected_key = hashlib.sha256(canonical_bytes([r['station_id'], spec['parameter_id'], r['period'], spec['aggregation_period']])).hexdigest()
            assert r['key'] == expected_key
            for source in r['source_cells']:
                d = raw(source['source_path'])
                assert d['rows'][source['row_index']][source['column_index']] == source['raw_value']
                actual = typed_cell(source['raw_value'], source['source_header'])
                assert actual['value_numeric'] == r['value_numeric'] and actual['missing'] == r['missing']
            counts['physical_records_checked'] += 1
            counts['physical_null'] += r['value_numeric'] is None
            counts['physical_zero'] += r['value_numeric'] == 0
            physical_tables[r['table_id']] += 1
    destination = DEST.parent / 'persona-alignment-qa-v1'
    with tempfile.TemporaryDirectory(dir=DEST.parent, prefix='persona-qa-') as tmp:
        temp = Path(tmp); by_reason = Counter(); by_table = Counter(); examples = []
        with (temp / 'recovered-wind-cells.jsonl').open('wb') as out:
            with (DEST / 'quarantine.jsonl').open(encoding='utf8') as f:
                for line in f:
                    q = json.loads(line); by_reason[q['reason']] += 1
                    if q['reason'] != 'HEADER_ROW_WIDTH_MISMATCH': continue
                    schema = schemas[q['schema_id']]; by_table[schema['table']] += 1
                    d = raw(q['source_path']); row = q['raw_row']
                    assert row == d['rows'][q['row_index']]
                    paths = align_wind_header(schema['table'], d['header_html'], len(row))
                    region = d['source_inputs'].get('region_05_1', 'ALL')
                    code, status = resolve_station(row[0], region, stations, names, regions)
                    counts['aligned_rows'] += 1; counts['aligned_identity_' + status] += 1
                    if len(examples) < 3:
                        examples.append({'source_path': q['source_path'], 'source_sha256': q['source_sha256'],
                                         'schema_id': q['schema_id'], 'row_index': q['row_index'],
                                         'raw_width': len(row), 'header_width': 21, 'leaf_width': 19})
                    if code is None: continue
                    for i, value in enumerate(row[1:], 1):
                        cell = {**typed_cell(value, paths[i]), 'station_id': code,
                                'entity_id': stations[code]['canonical_entity_id'], 'scope_id': scope['scope_id'],
                                'source_path': q['source_path'], 'source_sha256': q['source_sha256'],
                                'schema_id': q['schema_id'], 'row_index': q['row_index'], 'column_index': i,
                                'source_header': paths[i], 'source_inputs': d['source_inputs'],
                                'table_id': '05_1', 'loader_eligible': False,
                                'alignment_basis': 'EXACT_3_ROW_HEADER_18_PARENT_16_LEAVES_NO_VALUE_DISCARDED'}
                        # Combined parent mentions two units; do not infer one for every child.
                        cell['unit'] = None
                        if cell['value_numeric'] is not None: cell['value_kind'] = 'unclassified_numeric'
                        out.write(canonical_bytes(cell) + b'\n'); counts['recovered_source_cells'] += 1
        receipt = {'status': 'VERIFIED', 'no_dwh_or_kg_writes': True,
                   'baseline_manifest_sha256': sha(DEST / 'manifest.json'),
                   'physical_contract_unchanged': True, 'counts': dict(counts),
                   'physical_by_table': dict(physical_tables), 'quarantine_by_reason': dict(by_reason),
                   'width_mismatch_by_table': dict(by_table), 'alignment_examples': examples,
                   'artifact': {'path': 'recovered-wind-cells.jsonl', 'sha256': sha(temp / 'recovered-wind-cells.jsonl')},
                   'identity_proofs': identities, 'script_sha256': sha(__file__),
                   'interpretation': {'outside_reviewed_scope': 'Selection exclusion; not a source data error.',
                       'ambiguous_or_unresolved_identity': 'Not loaded; source-backed identity resolution still required.',
                       'wind_recovery': 'Cell archive only; combined percent/speed parent is not a physical-variable adapter.',
                       'empty_responses': 'Not evidence of source absence.'}}
        (temp / 'verification.json').write_bytes(canonical_bytes(receipt))
        if destination.exists():
            for p in temp.iterdir(): assert sha(p) == sha(destination / p.name), p.name
        else: os.rename(temp, destination)
    print(json.dumps({'output': str(destination), 'counts': dict(counts), 'sha256': sha(destination / 'verification.json')}))


if __name__ == '__main__': run()
