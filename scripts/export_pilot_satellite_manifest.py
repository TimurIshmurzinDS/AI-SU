"""Export compact public metadata from explicitly supplied verified archive jobs.

No database writes, raster copies, full STAC metadata or local paths are exported.
"""
from __future__ import annotations

import argparse
import calendar
from datetime import date
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.eo import archive_jobs
from scripts.ingest_pilot_satellite_archive import SCOPES


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def export_manifest(paths):
    exported, seen = [], set()
    for item in paths:
        path = Path(item)
        result = archive_jobs.load_published_result(path, verify_masks=True)
        plan = archive_jobs._load(path / 'plan.json')
        provenance = plan['provenance']
        scope = provenance.get('scope')
        if (result.get('state') not in {'COMPLETE', 'COMPLETED_WITH_GAPS'}
                or result.get('job_id') != path.name
                or result.get('geometry_sha256') != plan['grid']['geometry_sha256']
                or scope not in SCOPES or not provenance.get('component_id')):
            raise ValueError('Invalid completed pilot archive identity or scope')
        if path.name in seen:
            raise ValueError('Duplicate archive job')
        seen.add(path.name)
        months = []
        for original in result['monthly']:
            month_id = original['month']
            year, number = map(int, month_id.split('-'))
            catalogue_path = path / 'months' / month_id / 'catalogue.json'
            catalogue = archive_jobs._load(catalogue_path)
            inventory = {s['scene_id']: s for s in catalogue['scenes']}
            if len(inventory) != len(catalogue['scenes']):
                raise ValueError('Duplicate catalogue scene')
            contributions = {s['scene_id']: s.get('selected_pixels', 0) for s in original.get('sources', [])}
            if not contributions.keys() <= inventory.keys():
                raise ValueError('Composite source absent from catalogue')
            keys = {'month', 'state', 'quality_flags', 'scientific_validation', 'catalogue_state',
                'rejected_scene_count', 'valid_pixel_fraction', 'completed_tiles', 'missing_tiles',
                'observed_acquisition_days', 'association_method', 'target_association_state', 'scope',
                'sensitivity_scope', 'inside_pixels', 'valid_pixels', 'unknown_pixels', 'water_pixels'}
            keys.update(key for key in original if key.endswith('_area_km2') or key in {'water_area_lower_km2', 'water_area_upper_km2'})
            month = {key: original[key] for key in sorted(keys) if key in original}
            month.update(period_start=max(date(year, number, 1),date.fromisoformat(plan['start'])).isoformat(),
                period_end=min(date(year, number, calendar.monthrange(year, number)[1]),date.fromisoformat(plan['end'])).isoformat(),
                catalogue_sha256=_sha(catalogue_path), area_unit='km2', coverage_unit='fraction',
                scenes=[{'scene_id': identifier, 'provider': scene.get('provider'),
                    'source_url': scene.get('source_url'), 'acquisition_datetime': scene['acquisition_datetime'],
                    'selected_pixels': contributions.get(identifier, 0),
                    'used_in_composite': contributions.get(identifier, 0) > 0}
                    for identifier, scene in sorted(inventory.items())])
            months.append(month)
        exported.append({'job_id':path.name, 'canonical_entity_id':SCOPES[scope],
            'component_id':provenance['component_id'], 'object_scope':scope,
            'geometry_role':provenance.get('geometry_role'), 'geometry_sha256':result['geometry_sha256'],
            'method_version':result['method_version'], 'period_start':plan['start'], 'period_end':plan['end'],
            'state':result['state'], 'scientific_validation':result.get('scientific_validation','COMPUTED_UNVALIDATED'),
            'temporal_semantics':result.get('temporal_semantics'),
            'plan_sha256':_sha(path / 'plan.json'), 'result_sha256':_sha(path / 'result.json'),
            'publication_sha256':_sha(path / 'publication.json'), 'months':months})
    if not exported:
        raise ValueError('At least one completed archive is required')
    return {'schema_version':'ili-balkhash-satellite-manifest/v1',
        'source_catalogue':'https://earth-search.aws.element84.com/v1',
        'spatial_semantics':'REQUESTED_AOI_NOT_ENTIRE_WATER_BODY',
        'limitations':['Computed satellite classifications are not independently scientifically validated.',
            'Catalogue membership does not imply pixel contribution; used_in_composite requires selected_pixels > 0.',
            'Monthly composites are not single-date observations, turbine flow, net head or causal impact evidence.',
            'This public metadata manifest does not include the raw rasters needed to reproduce verification.'],
        'jobs':sorted(exported,key=lambda value:value['job_id'])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job_paths',nargs='+',type=Path)
    parser.add_argument('--output',type=Path,default=ROOT/'data/assessment_context/ili_balkhash_satellite_manifest.json')
    args = parser.parse_args()
    result = export_manifest(args.job_paths)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    print(json.dumps({'jobs':len(result['jobs']),'months':sum(len(job['months']) for job in result['jobs'])}))


if __name__ == '__main__':
    main()
