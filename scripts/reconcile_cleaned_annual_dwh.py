"""Read-only exact comparison of annual PDF candidates with the public daily DWH archive."""
import argparse
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
import gzip
import hashlib
import json
import os
from pathlib import Path
from sqlalchemy import create_engine, text


def comparison(value, unit, existing, source_status=None):
    if source_status == 'UNPARSED_TOKEN':
        return 'SOURCE_UNPARSED_REQUIRES_REVIEW'
    if not existing:
        return 'SOURCE_ONLY_MISSING' if value is None else 'SOURCE_ONLY_NUMERIC'
    if any(row['unit'] != unit for row in existing):
        return 'UNIT_CONFLICT'
    values = {None if row['value'] is None else Decimal(str(row['value'])) for row in existing}
    if len(values) != 1:
        return 'DWH_CONFLICT'
    old = next(iter(values))
    if value is None:
        return 'BOTH_SOURCE_MISSING' if old is None else 'SOURCE_MISSING_DWH_NUMERIC'
    if old is None:
        return 'SOURCE_NUMERIC_DWH_MISSING'
    return 'NUMERIC_MATCH' if Decimal(str(value)) == old else 'NUMERIC_DIFFERS'


QUERY = '''
WITH incoming AS (
 SELECT * FROM jsonb_to_recordset(CAST(:payload AS jsonb))
 AS i(cid text, entity text, day date, parameter text)
), params AS (
 SELECT parameter_id,parameter_name FROM dim_parameter
 WHERE domain='hydrology' AND parameter_name IN ('water_level','discharge')
)
SELECT i.cid,coalesce(jsonb_agg(DISTINCT jsonb_build_object('value',f.value_numeric,'unit',f.unit))
 FILTER (WHERE f.canonical_fact_id IS NOT NULL),'[]'::jsonb) AS existing
FROM incoming i LEFT JOIN params p ON p.parameter_name=i.parameter
LEFT JOIN fact_observation f ON f.entity_id=i.entity AND f.parameter_id=p.parameter_id
 AND f.observation_date=i.day AND f.domain='hydrology'
 AND f.canonical_metadata->>'source_name'='kazhydromet-public-hydro-history'
GROUP BY i.cid
'''


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--batch-size', type=int, default=3000)
    args = parser.parse_args()
    differences_path = args.output.with_name(args.output.stem + '.differences.jsonl')
    if args.output.exists() or differences_path.exists():
        raise FileExistsError('Immutable comparison receipt exists')
    if not 1 <= args.batch_size <= 10000:
        raise ValueError('Invalid batch size')
    engine = create_engine(os.environ['DWH_DATABASE_URL'])
    totals, groups, flags, examples = Counter(), {}, Counter(), []
    source_sha = digest(args.input)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with differences_path.open('x', encoding='utf-8') as differences, engine.connect() as connection:
        connection.execute(text('SET TRANSACTION READ ONLY'))
        connection.execute(text("SET LOCAL statement_timeout='180s'"))
        def flush(batch):
            payload = [{'cid': row['candidate_id'], 'entity': row['canonical_entity_id'],
                        'day': row['date'], 'parameter': row['parameter']} for row in batch]
            if len({p['cid'] for p in payload}) != len(payload):
                raise ValueError('Duplicate source candidate identity')
            result = {row['cid']: row['existing'] for row in connection.execute(text(QUERY), {'payload': json.dumps(payload)}).mappings()}
            if len(result) != len(batch):
                raise ValueError('Comparison result does not conserve candidates')
            for row in batch:
                status = comparison(row['value'], row['unit'], result[row['candidate_id']], row.get('status'))
                totals[status] += 1
                key = (row['source_year'], row['parameter'])
                groups.setdefault(key, Counter())[status] += 1
                if row['flags']:
                    flags[status] += 1
                if status not in ('NUMERIC_MATCH', 'BOTH_SOURCE_MISSING'):
                    difference = dict(row, comparison=status, dwh_values=result[row['candidate_id']])
                    differences.write(json.dumps(difference, ensure_ascii=False) + '\n')
                    if len(examples) < 100:
                        examples.append(difference)
            print(json.dumps({'compared': sum(totals.values())}), flush=True)
        with gzip.open(args.input, 'rt', encoding='utf-8') as stream:
            batch = []
            for line in stream:
                batch.append(json.loads(line))
                if len(batch) >= args.batch_size:
                    flush(batch)
                    batch = []
            if batch:
                flush(batch)
    engine.dispose()
    receipt = {'status': 'READ_ONLY_COMPARISON_COMPLETE', 'captured_at': datetime.now(timezone.utc).isoformat(),
               'input_path': str(args.input), 'input_sha256': source_sha, 'source_namespace': 'kazhydromet-public-hydro-history',
               'totals': dict(totals), 'source_flagged_counts': dict(flags), 'compared_records': sum(totals.values()),
               'groups': [{'year': year, 'parameter': parameter, 'counts': dict(counts)} for (year, parameter), counts in sorted(groups.items())],
               'difference_examples': examples, 'differences_artifact': {'path': str(differences_path), 'sha256': digest(differences_path)},
               'query': QUERY, 'dwh_written': False,
               'limitations': ['A numeric match is not an independent validation of source flags or datum.',
                               'Source-only candidates remain unapproved until station and methodological notes are reviewed.',
                               'Multiple PDF editions of the same date are counted as separate provenance candidates, never added together.']}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(receipt, stream, ensure_ascii=False, indent=2)
    print(json.dumps({'status': receipt['status'], 'compared_records': receipt['compared_records'], 'totals': dict(totals)}))


if __name__ == '__main__':
    main()
