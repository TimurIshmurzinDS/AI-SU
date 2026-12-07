"""Independently audit immutable archive inputs and CURRENT basin identities."""
import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from shapely.geometry import Point, shape
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'output/ecodata-kazhydromet-closure-20261118'


def sha_file(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def checked_file(root, relative_path, expected_sha):
    root = Path(root).resolve()
    path = (root / relative_path).resolve()
    if not path.is_relative_to(root):
        raise ValueError('Archive path escapes project')
    if sha_file(path) != expected_sha:
        raise ValueError('SHA mismatch: ' + relative_path)
    return path


def reconcile_stations(registries, basin):
    stations = {}
    for registry in registries:
        for row in registry:
            code = str(row['station_id'])
            identity = {key: row[key] for key in ('canonical_entity_id', 'canonical_name', 'coordinates')}
            if code in stations and any(stations[code][key] != value for key, value in identity.items()):
                raise ValueError('Conflicting station identity: ' + code)
            stations[code] = {'station_id': code, **identity,
                              'within_current_scope': bool(basin.covers(Point(row['coordinates'])))}
    return stations


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError('Immutable audit receipt exists')
    scope_path = ROOT / 'data/assessment_context/balkhash-alakol-kz-scope.json'
    scope = json.loads(scope_path.read_text(encoding='utf-8'))
    boundary_path = checked_file(ROOT, scope['boundary']['path'], scope['boundary']['sha256'])
    basin = unary_union([shape(f['geometry']) for f in json.loads(boundary_path.read_text())['features']])
    if not basin.is_valid or basin.is_empty:
        raise ValueError('Invalid current boundary')
    registry_paths = [ROOT / 'output/basin-coverage/geoai-20261117/kazhydromet-climate/dwh-station-identity-registry.json',
                      ROOT / 'output/basin-coverage/balkhash-alakol-kz-20261118/kazhydromet-climate-additions/dwh-station-identity-registry.json']
    stations = reconcile_stations([json.loads(p.read_text(encoding='utf-8')) for p in registry_paths], basin)
    subdaily = []
    for path in sorted((BASE / 'climate/subdaily-all42/raw').glob('*.xlsx')):
        proof_path = path.with_name(path.name + '.proof.json')
        proof = json.loads(proof_path.read_text(encoding='utf-8'))
        checked_file(ROOT, path.relative_to(ROOT).as_posix(), proof['sha256'])
        code = str(proof['station_id'])
        if path.name != code + '-3h-all.xlsx' or proof['type'] != '3h' or path.stat().st_size != proof['bytes']:
            raise ValueError('Subdaily file identity mismatch')
        if proof['source_url'] != 'http://ecodata.kz:3838/dm_climat_ru/':
            raise ValueError('Unexpected source')
        if code not in stations or not stations[code]['within_current_scope']:
            raise ValueError('Unconfirmed/outside station: ' + code)
        subdaily.append({'path': path.relative_to(ROOT).as_posix(), 'sha256': proof['sha256'],
                         'proof_sha256': sha_file(proof_path), 'bytes': proof['bytes'],
                         'canonical_entity_id': stations[code]['canonical_entity_id'], 'station_id': code})
    if {r['station_id'] for r in subdaily} != {code for code, s in stations.items() if s['within_current_scope']}:
        raise ValueError('Archive does not match current reviewed station registry')
    annual_path = BASE / 'kazhydromet/annual-parser-receipt.json'
    annual = json.loads(annual_path.read_text(encoding='utf-8'))['records']
    if [r['year'] for r in annual] != list(range(2001, 2025)):
        raise ValueError('Annual edition inventory incomplete')
    for record in annual:
        if record['status'] != 'RAW_VERIFIED':
            raise ValueError('Unverified annual edition')
        checked_file(ROOT, record['raw_path'], record['sha256'])
        checked_file(ROOT, record['text_path'], record['text_sha256'])
    receipt = {'status': 'PASS', 'captured_at': datetime.now(timezone.utc).isoformat(),
               'scope_id': scope['scope_id'], 'scope_sha256': sha_file(scope_path),
               'boundary_sha256': scope['boundary']['sha256'], 'stations': list(stations.values()),
               'registry_inputs': [{'path': p.relative_to(ROOT).as_posix(), 'sha256': sha_file(p)} for p in registry_paths],
               'subdaily': subdaily, 'annual': annual, 'annual_receipt_sha256': sha_file(annual_path),
               'note': 'Byte integrity and basin identity only. Typed extraction and date/unit validation are separate checks.',
               'dwh_written': False}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(receipt, stream, ensure_ascii=False, indent=2)
    print(json.dumps({'status': receipt['status'], 'subdaily_files': len(subdaily), 'annual_files': len(annual),
                      'stations_inside': sum(s['within_current_scope'] for s in stations.values()),
                      'output': str(args.output)}))


if __name__ == '__main__':
    main()
