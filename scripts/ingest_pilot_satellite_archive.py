"""Import verified published archive composites into separate additive pilot tables.

Dry run by default. Catalogue membership is distinct from pixel contribution.
Existing eo_scene/fact_eo_obs and local archive files are never modified.
"""
from __future__ import annotations

import argparse
import calendar
from datetime import date
import hashlib
import json
from pathlib import Path
import sys

from sqlalchemy import inspect, text

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.eo import archive_jobs
from backend.eo.archive_analysis import BALKHASH_ENTITY_ID, ILI_ENTITY_ID

SCOPES = {'BALKHASH_LAKE': BALKHASH_ENTITY_ID,
          'ILI_KAZAKHSTAN_RIVER': ILI_ENTITY_ID, 'ILI_DELTA': ILI_ENTITY_ID}
SCHEMA = [
    '''CREATE TABLE IF NOT EXISTS pilot_satellite_month (
        job_id TEXT NOT NULL, month TEXT NOT NULL,
        canonical_entity_id TEXT NOT NULL REFERENCES dim_entity(entity_id),
        component_id TEXT NOT NULL, object_scope TEXT NOT NULL,
        period_start TEXT NOT NULL, period_end TEXT NOT NULL, quality_state TEXT NOT NULL,
        scientific_validation TEXT NOT NULL, metadata_json TEXT NOT NULL,
        PRIMARY KEY(job_id, month))''',
    '''CREATE TABLE IF NOT EXISTS pilot_satellite_scene (
        scene_id TEXT PRIMARY KEY, provider TEXT, acquisition_datetime TEXT NOT NULL,
        metadata_json TEXT NOT NULL, source_url TEXT)''',
    '''CREATE TABLE IF NOT EXISTS bridge_pilot_satellite_scene (
        job_id TEXT NOT NULL, month TEXT NOT NULL,
        scene_id TEXT NOT NULL REFERENCES pilot_satellite_scene(scene_id),
        used_in_composite BOOLEAN NOT NULL,
        PRIMARY KEY(job_id, month, scene_id),
        FOREIGN KEY(job_id, month) REFERENCES pilot_satellite_month(job_id, month))''',
]


def _json(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ingest_archive(paths, db, *, apply=False):
    months, scenes, bridges = {}, {}, {}
    for item in paths:
        path = Path(item).resolve()
        result = archive_jobs.load_published_result(path, verify_masks=True)
        plan = archive_jobs._load(path / 'plan.json')
        if (result.get('state') not in {'COMPLETE', 'COMPLETED_WITH_GAPS'}
                or result.get('job_id') != path.name
                or result.get('geometry_sha256') != plan['grid']['geometry_sha256']):
            raise ValueError('Invalid completed archive identity')
        provenance = plan['provenance']
        scope = provenance.get('scope')
        if scope not in SCOPES or not provenance.get('component_id'):
            raise ValueError('Unmapped archive scope or component')
        for month in result['monthly']:
            key = path.name, month['month']
            if key in months:
                raise ValueError('Duplicate job/month input')
            year, number = map(int, month['month'].split('-'))
            start = max(date(year, number, 1), date.fromisoformat(plan['start']))
            end = min(date(year, number, calendar.monthrange(year, number)[1]), date.fromisoformat(plan['end']))
            catalogue_path = path / 'months' / month['month'] / 'catalogue.json'
            catalogue = archive_jobs._load(catalogue_path)
            inventory = {scene['scene_id']: scene for scene in catalogue['scenes']}
            if len(inventory) != len(catalogue['scenes']):
                raise ValueError('Duplicate catalogue scene identity')
            used = {scene['scene_id'] for scene in month.get('sources', [])
                    if scene.get('selected_pixels', 0) > 0}
            if not {scene['scene_id'] for scene in month.get('sources', [])}.issubset(inventory):
                raise ValueError('Composite source absent from catalogue')
            months[key] = dict(job_id=path.name, month=month['month'], canonical_entity_id=SCOPES[scope],
                component_id=provenance['component_id'], object_scope=scope,
                period_start=start.isoformat(), period_end=end.isoformat(), quality_state=month['state'],
                scientific_validation=result.get('scientific_validation', 'COMPUTED_UNVALIDATED'),
                metadata_json=_json({'published_month': month, 'provenance': provenance,
                    'archive_path': str(path), 'plan_sha256': _sha(path / 'plan.json'),
                    'result_sha256': _sha(path / 'result.json'), 'catalogue_sha256': _sha(catalogue_path),
                    'publication_sha256': _sha(path / 'publication.json'),
                    'method_version': result.get('method_version'),
                    'temporal_semantics': result.get('temporal_semantics'),
                    'spatial_semantics': 'REQUESTED_AOI_NOT_ENTIRE_WATER_BODY',
                    'catalogue_state': catalogue['state'], 'catalogue_rejected': catalogue.get('rejected', []),
                    'association_semantics': 'CATALOGUE_INVENTORY; used_in_composite means selected_pixels > 0'}))
            for identifier, scene in inventory.items():
                row = dict(scene_id=identifier, provider=scene.get('provider'),
                    acquisition_datetime=scene['acquisition_datetime'], source_url=scene.get('source_url'),
                    metadata_json=_json(scene))
                if identifier in scenes and scenes[identifier] != row:
                    raise ValueError('Conflicting catalogue scene identity')
                scenes[identifier] = row
                bridges[key + (identifier,)] = dict(job_id=key[0], month=key[1], scene_id=identifier,
                                                  used_in_composite=identifier in used)
    if not months:
        raise ValueError('At least one published month is required')
    with db.begin() as connection:
        for entity_id in {row['canonical_entity_id'] for row in months.values()}:
            if not connection.execute(text('SELECT entity_id FROM dim_entity WHERE entity_id=:id'), {'id': entity_id}).first():
                raise ValueError('Canonical scope entity missing from dim_entity')
        if inspect(connection).has_table('pilot_satellite_scene'):
            for row in scenes.values():
                previous = connection.execute(text('SELECT * FROM pilot_satellite_scene WHERE scene_id=:scene_id'), row).mappings().first()
                if previous and any(previous[k] != row[k] for k in row):
                    raise ValueError('Existing scene identity conflicts with archive')
        if inspect(connection).has_table('pilot_satellite_month'):
            for row in months.values():
                previous = connection.execute(text('SELECT metadata_json FROM pilot_satellite_month WHERE job_id=:job_id AND month=:month'), row).scalar_one_or_none()
                if previous:
                    old_metadata, new_metadata = json.loads(previous), json.loads(row['metadata_json'])
                    for digest_key in ('result_sha256', 'plan_sha256', 'catalogue_sha256', 'publication_sha256'):
                        if old_metadata.get(digest_key) != new_metadata[digest_key]:
                            raise ValueError(f'Published month identity already has different {digest_key} checksum')
        if apply:
            for ddl in SCHEMA:
                connection.execute(text(ddl))
            for table, rows, keys in (
                ('pilot_satellite_month', months.values(), ('job_id', 'month')),
                ('pilot_satellite_scene', scenes.values(), ('scene_id',)),
                ('bridge_pilot_satellite_scene', bridges.values(), ('job_id', 'month', 'scene_id')),
            ):
                for row in rows:
                    columns = list(row)
                    updates = ','.join(f'{column}=excluded.{column}' for column in columns if column not in keys)
                    connection.execute(text(f'INSERT INTO {table} ({",".join(columns)}) VALUES ({",".join(":" + c for c in columns)}) ON CONFLICT ({",".join(keys)}) DO UPDATE SET {updates}'), row)
    return {'applied': apply, 'months': len(months), 'scenes': len(scenes), 'associations': len(bridges),
            'used_scene_associations': sum(row['used_in_composite'] for row in bridges.values()),
            'original_eo_tables_modified': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job_paths', nargs='+', type=Path)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    from backend.analytics.service import engine
    print(_json(ingest_archive(args.job_paths, engine(), apply=args.apply)))


if __name__ == '__main__':
    main()
