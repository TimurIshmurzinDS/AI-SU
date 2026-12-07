"""Independent streaming audit of completed station cleaning outputs (no writes to data)."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import pyarrow.parquet as pq
import pyarrow.compute as pc
from collections import Counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.verify_archive_cleaning_inputs import sha_file


def verify_station(folder, contract=None, cells=False):
    manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
    for artifact in manifest['artifacts']:
        path = Path(artifact['path']).resolve()
        if not path.is_relative_to(folder.resolve()):
            raise ValueError('Artifact path escapes station output')
        if path.stat().st_size != artifact['bytes'] or sha_file(path) != artifact['sha256']:
            raise ValueError('Artifact integrity mismatch')
    row_counts = {name: pq.ParquetFile(folder / (name + '.parquet')).metadata.num_rows
                  for name in ('typed-source-rows', 'clean', 'duplicates', 'quarantine')}
    assert row_counts['typed-source-rows'] == manifest['raw_rows']
    assert row_counts['clean'] == manifest['clean_rows']
    assert row_counts['duplicates'] == manifest['duplicate_rows']
    assert row_counts['quarantine'] == manifest['quarantine_rows']
    assert manifest['raw_rows'] == sum(row_counts[n] for n in ('clean', 'duplicates', 'quarantine'))
    clean_keys = set()
    for batch in pq.ParquetFile(folder / 'clean.parquet').iter_batches(batch_size=4096,
            columns=['row_identity', 'canonical_entity_id', 'station_code', 'source_date', 'source_term_hour', 'time_basis', 'row_issue', 'source_sha256']):
        for row in batch.to_pylist():
            assert row['row_issue'] is None and row['row_identity']
            assert row['row_identity'] not in clean_keys
            clean_keys.add(row['row_identity'])
            assert row['station_code'] == manifest['station_code']
            assert row['canonical_entity_id'] == manifest['canonical_entity_id']
            assert row['source_sha256'] == manifest['source_sha256']
            assert row['time_basis'] == 'UNKNOWN_SOURCE_TIME_BASIS'
            assert row['source_term_hour'] in range(0, 24, 3)
            assert manifest['actual_source_date_range'][0] <= row['source_date'] <= manifest['actual_source_date_range'][1]
    for batch in pq.ParquetFile(folder / 'quarantine.parquet').iter_batches(batch_size=4096, columns=['row_identity', 'row_issue']):
        for row in batch.to_pylist():
            assert row['row_issue']
            assert row['row_identity'] not in clean_keys
    for batch in pq.ParquetFile(folder / 'duplicates.parquet').iter_batches(batch_size=4096, columns=['row_identity', 'row_issue']):
        for row in batch.to_pylist():
            assert row['row_issue'] == 'EXACT_DUPLICATE_SOURCE_ROW'
            assert row['row_identity'] in clean_keys
    cell_counts = Counter()
    if cells:
        for batch in pq.ParquetFile(folder / 'clean.parquet').iter_batches(batch_size=8192, columns=[p['code'] for p in contract['parameters']]):
            for parameter in contract['parameters']:
                column = batch.column(batch.schema.get_field_index(parameter['code']))
                statuses = pc.struct_field(column, 'status')
                for value in pc.value_counts(statuses).to_pylist():
                    cell_counts[value['values']] += value['counts']
                numeric = pc.struct_field(column, 'numeric_value')
                categories = pc.struct_field(column, 'category_code')
                if parameter['categorical']:
                    assert numeric.null_count == len(numeric)
                else:
                    assert categories.null_count == len(categories)
                assert pc.all(pc.is_finite(numeric)).as_py() is not False
                bounds = contract.get('physical_ranges_inclusive', {}).get(parameter['code'])
                if bounds:
                    extrema = pc.min_max(numeric).as_py()
                    if extrema['min'] is not None:
                        lower, upper = bounds
                        assert lower is None or extrema['min'] >= lower
                        assert upper is None or extrema['max'] <= upper
        assert dict(cell_counts) == manifest['cell_status_counts_by_row_partition']['clean']
        assert sum(cell_counts.values()) == manifest['clean_rows'] * len(contract['parameters'])
    return {'station_code': manifest['station_code'], 'manifest_sha256': sha_file(folder / 'manifest.json'), 'row_counts': row_counts,
            'independently_verified_clean_cell_counts': dict(cell_counts)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--folder', type=Path, default=ROOT / 'output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/subdaily')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--cells', action='store_true')
    args = parser.parse_args()
    contract = json.loads((args.folder / 'cleaning-contract.json').read_text(encoding='utf-8')) if args.cells else None
    results = [verify_station(path.parent, contract, args.cells) for path in sorted(args.folder.glob('*/manifest.json'))]
    receipt = {'status': 'PASS_COMPLETED_STATIONS_ONLY', 'captured_at': datetime.now(timezone.utc).isoformat(),
               'verified_stations': len(results), 'stations': results,
               'limitation': 'Verifies structure, integrity, identity, partition and time preservation; no assertion of source measurement accuracy.'}
    if len(results) == 42 and (args.folder / 'manifest.json').exists():
        receipt['status'] = 'PASS_ALL_42_STATIONS'
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(receipt, stream, indent=2)
    print(json.dumps({key: value for key, value in receipt.items() if key != 'stations'}))


if __name__ == '__main__':
    main()
