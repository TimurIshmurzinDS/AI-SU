"""Independent source-cell readback for the cleaned climate statistics subset."""
import argparse
from collections import Counter
from decimal import Decimal
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.verify_archive_cleaning_inputs import sha_file


def verify(folder, supplement=None):
    manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
    for artifact in manifest['artifacts']:
        path = folder / artifact['name']
        assert path.stat().st_size == artifact['bytes'] and sha_file(path) == artifact['sha256']
    identities = json.loads((folder / 'station-identities.json').read_text(encoding='utf-8'))
    counts = manifest['counts']
    assert counts['raw_rows'] == counts['matched_rows'] + counts['quarantine_rows']
    cell_counts = Counter()
    with (folder / 'cells.jsonl').open(encoding='utf-8') as stream:
        for line in stream:
            row = json.loads(line)
            assert row['loader_eligible'] is False
            assert row['observation_date'] is None
            assert row['station_id'] in identities
            cell_counts[row['value_kind']] += 1
    assert sum(cell_counts.values()) == counts['cells']
    assert all(n == counts['cell_' + kind] for kind, n in cell_counts.items())

    @lru_cache(maxsize=32)
    def source(relative_path):
        path = (ROOT / relative_path).resolve()
        assert path.is_relative_to(ROOT)
        proof = json.loads(path.with_name(path.name + '.proof.json').read_text(encoding='utf-8'))
        assert sha_file(path) == proof['sha256']
        return json.loads(path.read_text(encoding='utf-8')), proof

    keys, numeric, missing, links, parameters = set(), 0, 0, 0, Counter()
    inputs = [folder / 'physical-observations.jsonl']
    expected_records = counts['physical_observations']
    if supplement:
        extra = json.loads((supplement / 'manifest.json').read_text(encoding='utf-8'))
        assert extra['baseline_manifest_sha256'] == sha_file(folder / 'manifest.json')
        for artifact in extra['artifacts']:
            assert sha_file(supplement / artifact['name']) == artifact['sha256']
        assert not extra['exclude_conflict_keys_from_combined_view']
        inputs.append(supplement / 'physical-observations.jsonl')
        expected_records += extra['counts']['physical_additional_unique']
    for input_path in inputs:
      with input_path.open(encoding='utf-8') as stream:
        for line in stream:
            row = json.loads(line)
            assert row['key'] not in keys
            keys.add(row['key'])
            assert row['loader_eligible'] and row['observation_date'] is None
            assert row['unit'] in ('degC', 'mm')
            assert row['entity_id'] == identities[row['station_id']]['canonical_entity_id']
            assert row['scope_id'] == manifest['scope_id']
            assert row['source_cells']
            parameters[row['parameter_id']] += 1
            for cell in row['source_cells']:
                raw, proof = source(cell['source_path'])
                assert proof['sha256'] == cell['source_sha256']
                assert raw['rows'][cell['row_index']][cell['column_index']] == cell['raw_value']
                assert cell['parameter_id'] == row['parameter_id'] and cell['period'] == row['period']
                assert cell['unit'] == row['unit'] and cell['station_id'] == row['station_id']
                assert cell['value_numeric'] == row['value_numeric'] and cell['missing'] == row['missing']
                if not row['missing']:
                    assert Decimal(str(cell['raw_value']).strip().replace(',', '.')) == Decimal(str(row['value_numeric']))
                links += 1
            if row['missing']:
                assert row['value_numeric'] is None
                missing += 1
            else:
                assert row['value_numeric'] is not None
                numeric += 1
    assert len(keys) == expected_records
    if not supplement:
        assert numeric == counts['physical_numeric_observations'] and missing == counts['physical_missing_observations']
    return {'status': 'PASS', 'manifest_sha256': sha_file(folder / 'manifest.json'),
            'source_cells': sum(cell_counts.values()), 'physical_records': len(keys),
            'numeric_records': numeric, 'missing_records': missing, 'source_readback_links': links,
            'parameters': dict(parameters), 'dwh_written': False,
            'limitation': 'Source readback, scope identity and structural checks; scientific parameter definitions remain source qualified.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--folder', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--supplement', type=Path)
    args = parser.parse_args()
    result = verify(args.folder, args.supplement)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
    print(json.dumps({k: v for k, v in result.items() if k != 'parameters'}))


if __name__ == '__main__':
    main()
