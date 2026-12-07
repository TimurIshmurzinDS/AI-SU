"""Flag internal inconsistencies for review; never choose or rewrite source values."""
import argparse
from collections import Counter, defaultdict
from decimal import Decimal
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.verify_archive_cleaning_inputs import sha_file


def check_values(values):
    issues = []
    rain = ['precipitation_day_sum', 'precipitation_night_sum', 'precipitation_sum']
    if all(values.get(key) is not None for key in rain):
        day, night, total = [Decimal(str(values[key])) for key in rain]
        if abs(day + night - total) > Decimal('0.2'):
            issues.append({'rule': 'PRECIPITATION_COMPONENT_SUM', 'parameters': rain})
    for medium in ('air', 'surface_soil'):
        keys = [medium + '_temperature_' + statistic for statistic in
                ('absolute_minimum', 'mean_minimum', 'mean', 'mean_maximum', 'absolute_maximum')]
        available = [key for key in keys if values.get(key) is not None]
        for lower, upper in zip(available, available[1:]):
            if Decimal(str(values[lower])) > Decimal(str(values[upper])):
                issues.append({'rule': 'TEMPERATURE_STATISTIC_ORDER', 'parameters': [lower, upper]})
    return issues


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    groups = defaultdict(dict)
    with args.input.open(encoding='utf-8') as stream:
        for line in stream:
            row = json.loads(line)
            key = json.dumps([row['entity_id'], row['period'], row['aggregation_period']], sort_keys=True)
            if row['parameter_id'] in groups[key]:
                raise ValueError('Repeated parameter within same station/period')
            groups[key][row['parameter_id']] = row
    findings = []
    for encoded, rows in groups.items():
        for issue in check_values({key: row['value_numeric'] for key, row in rows.items()}):
            findings.append({'station_period': json.loads(encoded), **issue,
                             'records': [{'key': rows[key]['key'], 'parameter': key, 'value': rows[key]['value_numeric'],
                                          'source_path': rows[key]['source_path'], 'source_sha256': rows[key]['source_sha256']} for key in issue['parameters']],
                             'action': 'REVIEW_SOURCE_AND_AGGREGATION_METHOD; DO_NOT_AUTO_REPAIR'})
    result = {'status': 'REVIEW_REQUIRED' if findings else 'PASS_SPECIFIED_RULES',
              'input_sha256': sha_file(args.input), 'groups_checked': len(groups),
              'rules': ['precipitation day+night versus total; absolute tolerance0.2mm for rounding',
                        'temperature absolute minimum <= mean minimum <= mean <= mean maximum <= absolute maximum'],
              'findings_by_rule': dict(Counter(row['rule'] for row in findings)), 'findings': findings,
              'limitations': ['A flag is not a correction. Different missing-data denominators or source methods require review.',
                              'Passing these rules does not establish period completeness or measurement accuracy.'],
              'dwh_written': False}
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
    print(json.dumps({key: result[key] for key in ('status', 'groups_checked', 'findings_by_rule')}))


if __name__ == '__main__':
    main()
