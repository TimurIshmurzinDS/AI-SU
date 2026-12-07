"""Exclusive three-process coordinator for the frozen, station-isolated recipe."""
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
import json
import os
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import clean_climate_subdaily as kernel


def worker(job):
    source, destination, station, period = job
    return kernel.clean_workbook(source, destination, station, period)


def main():
    source = ROOT / 'output/ecodata-kazhydromet-closure-20261118/climate/subdaily-all42'
    output = ROOT / 'output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/subdaily/recipe-v2'
    scope = ROOT / 'data/assessment_context/balkhash-alakol-kz-scope.json'
    contract = kernel.read(output / 'cleaning-contract.json')
    if contract['script_sha256'] != kernel.digest(kernel.__file__):
        raise ValueError('Frozen kernel changed')
    if contract['source_plan_sha256'] != kernel.digest(source / 'request-plan.json'):
        raise ValueError('Frozen request changed')
    if contract['scope_manifest_sha256'] != kernel.digest(scope):
        raise ValueError('Scope changed')
    registry = {}
    for proof in contract['station_identity_proofs']:
        if kernel.digest(proof['path']) != proof['sha256']:
            raise ValueError('Identity proof changed')
        if Path(proof['path']).name == 'dwh-station-identity-registry.json':
            for station in kernel.read(proof['path']):
                if station['station_id'] in registry:
                    raise ValueError('Duplicate identity')
                registry[station['station_id']] = station
    from scripts.basin_analysis_scope import load_analysis_scope
    from shapely.geometry import Point
    basin = load_analysis_scope(scope)['basin']
    plan = kernel.read(source / 'request-plan.json')
    codes = [s['station_id'] for s in plan['stations']]
    if len(codes) != 42 or len(set(codes)) != 42 or set(codes) != set(registry):
        raise ValueError('Station set differs')
    jobs = []
    for station in plan['stations']:
        code = station['station_id']
        canonical = registry[code]
        if not basin.covers(Point(canonical['coordinates'])) or canonical['canonical_name'] != station['archive_name']:
            raise ValueError('Station scope or identity differs')
        raw = source / 'raw' / f'{code}-3h-all.xlsx'
        proof = kernel.read(raw.with_suffix('.xlsx.proof.json'))
        if (proof['station_id'] != code or proof['type'] != '3h'
                or proof['source_url'] != 'http://ecodata.kz:3838/dm_climat_ru/'
                or proof['dates'] != [plan['requested_start'], plan['requested_end']]
                or proof['parameters'] != [p['code'] for p in kernel.PARAMETERS]
                or proof['sha256'] != kernel.digest(raw) or proof['bytes'] != raw.stat().st_size):
            raise ValueError('Raw source proof differs')
        destination = output / code
        if (destination / 'manifest.json').exists():
            continue  # Final unchanged kernel rehashes every cached artifact.
        if destination.exists():
            raise ValueError('Incomplete station output needs explicit preservation')
        jobs.append((raw, destination, {**station, 'canonical_entity_id': canonical['canonical_entity_id']}, proof['dates']))
    # Exclusive creation prevents another coordinator from racing station folders.
    ownership = output / 'parallel-ownership.json'
    with ownership.open('x', encoding='utf-8') as handle:
        json.dump({'pid': os.getpid(), 'workers': 3, 'kernel_sha256': contract['script_sha256'],
                   'coordinator_sha256': kernel.digest(__file__),
                   'station_codes': [j[2]['station_id'] for j in jobs],
                   'rule': 'Only this coordinator owns remaining station directories; finalizer starts after all workers finish.'}, handle, indent=2)
    with ProcessPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(worker, job) for job in jobs]
        for future in as_completed(futures):
            result = future.result()
            print(json.dumps({k: result[k] for k in ['station_code', 'raw_rows', 'clean_rows', 'quarantine_rows']}), flush=True)
    result = kernel.run(source, output, scope)
    print(json.dumps({'status': result['status'], 'stations': result['stations'], 'totals': result['totals']}), flush=True)


if __name__ == '__main__':
    main()
