import json

import pytest
from sqlalchemy import create_engine, inspect, text

from backend.eo import archive_jobs as jobs
from backend.eo.archive_analysis import BALKHASH_ENTITY_ID
from backend.eo.test_archive_analysis import create, reader
from backend.eo.test_full_extent import scene
from scripts.ingest_pilot_satellite_archive import ingest_archive


class Catalogue:
    def discover(self, _geometry, start, _end, **_kwargs):
        items = []
        for suffix in ('used', 'catalogue-only'):
            item = scene(start + suffix)
            item.update(acquisition_datetime=start + 'T06:00:00Z', provider='earth_search_open',
                        source_url='https://example.org/' + item['scene_id'])
            if suffix == 'catalogue-only':
                item['geometry'] = {'type': 'Polygon', 'coordinates': [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]]}
            items.append(item)
        return {'state': 'COMPLETE', 'scenes': items, 'rejected': []}


@pytest.fixture
def db():
    engine = create_engine('sqlite://')
    with engine.begin() as connection:
        connection.execute(text('CREATE TABLE dim_entity (entity_id TEXT PRIMARY KEY)'))
        connection.execute(text('INSERT INTO dim_entity VALUES (:id)'), {'id': BALKHASH_ENTITY_ID})
        connection.execute(text('CREATE TABLE fact_eo_obs (original TEXT)'))
        connection.execute(text("INSERT INTO fact_eo_obs VALUES ('unchanged')"))
    return engine


def published(tmp_path, **kwargs):
    path = create(tmp_path, start='2024-01-10', end='2024-01-25', **kwargs)
    jobs.run_job(path, archive=Catalogue(), reader=reader)
    return path


def test_dry_run_then_idempotent_apply_preserves_exact_month_and_originals(tmp_path, db):
    path = published(tmp_path)
    original = jobs.load_published_result(path, verify_masks=True)
    snapshot = {str(p.relative_to(path)): p.read_bytes() for p in path.rglob('*') if p.is_file()}
    report = ingest_archive([path], db)
    assert report['months'] == 1 and report['scenes'] == 2
    assert 'pilot_satellite_month' not in inspect(db).get_table_names()
    ingest_archive([path], db, apply=True)
    ingest_archive([path], db, apply=True)
    with db.connect() as connection:
        row = connection.execute(text('SELECT * FROM pilot_satellite_month')).mappings().one()
        assert row['period_start'] == '2024-01-10' and row['period_end'] == '2024-01-25'
        assert row['canonical_entity_id'] == BALKHASH_ENTITY_ID
        assert row['scientific_validation'] == 'COMPUTED_UNVALIDATED'
        assert json.loads(row['metadata_json'])['published_month'] == original['monthly'][0]
        assert sorted(connection.execute(text('SELECT used_in_composite FROM bridge_pilot_satellite_scene')).scalars()) == [0, 1]
        assert connection.execute(text('SELECT original FROM fact_eo_obs')).scalar_one() == 'unchanged'
    assert snapshot == {str(p.relative_to(path)): p.read_bytes() for p in path.rglob('*') if p.is_file()}


def test_unpublished_job_cannot_create_tables(tmp_path, db):
    with pytest.raises((ValueError, FileNotFoundError)):
        ingest_archive([create(tmp_path)], db, apply=True)
    assert 'pilot_satellite_month' not in inspect(db).get_table_names()


def test_corrupted_mask_blocks_import(tmp_path, db):
    path = published(tmp_path)
    mask = next(path.rglob('*.tif'))
    mask.write_bytes(b'corrupted')
    with pytest.raises(ValueError):
        ingest_archive([path], db, apply=True)
    assert 'pilot_satellite_month' not in inspect(db).get_table_names()


def test_unknown_scope_blocks_import(tmp_path, db):
    path = published(tmp_path, scope='UNREVIEWED_SCOPE')
    with pytest.raises(ValueError, match='scope'):
        ingest_archive([path], db, apply=True)
    assert 'pilot_satellite_month' not in inspect(db).get_table_names()


def test_catalogue_scene_identity_conflict_blocks_import(tmp_path, db):
    path = published(tmp_path)
    ingest_archive([path], db, apply=True)
    with db.begin() as connection:
        connection.execute(text("UPDATE pilot_satellite_scene SET provider='other'"))
    with pytest.raises(ValueError, match='identity'):
        ingest_archive([path], db, apply=True)


def test_catalogue_checksum_is_verified(tmp_path, db):
    path = published(tmp_path)
    catalogue = path / 'months' / '2024-01' / 'catalogue.json'
    payload = json.loads(catalogue.read_text())
    payload['scenes'][0]['source_url'] = 'https://example.org/tampered'
    catalogue.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match='CHECKSUM'):
        ingest_archive([path], db, apply=True)
    assert 'pilot_satellite_month' not in inspect(db).get_table_names()


def test_missing_canonical_entity_blocks_import_before_ddl(tmp_path, db):
    path = published(tmp_path)
    with db.begin() as connection:
        connection.execute(text('DELETE FROM dim_entity'))
    with pytest.raises(ValueError, match='Canonical'):
        ingest_archive([path], db, apply=True)
    assert 'pilot_satellite_month' not in inspect(db).get_table_names()


@pytest.mark.parametrize('digest_key', ['result_sha256','plan_sha256','catalogue_sha256','publication_sha256'])
def test_existing_month_cannot_silently_replace_evidence(tmp_path, db, digest_key):
    path = published(tmp_path)
    ingest_archive([path], db, apply=True)
    with db.begin() as connection:
        previous = json.loads(connection.execute(text('SELECT metadata_json FROM pilot_satellite_month')).scalar_one())
        previous[digest_key] = 'different'
        connection.execute(text('UPDATE pilot_satellite_month SET metadata_json=:value'), {'value': json.dumps(previous)})
    with pytest.raises(ValueError, match='checksum'):
        ingest_archive([path], db, apply=True)


def test_catalogue_only_removal_cannot_leave_stale_bridges(tmp_path, db):
    path = published(tmp_path)
    ingest_archive([path], db, apply=True)
    catalogue_path = path / 'months' / '2024-01' / 'catalogue.json'
    catalogue = jobs._load(catalogue_path)
    catalogue['scenes'] = [s for s in catalogue['scenes'] if not s['scene_id'].endswith('catalogue-only')]
    jobs._atomic_json(catalogue_path, catalogue)
    with pytest.raises(ValueError, match='catalogue_sha256 checksum'):
        ingest_archive([path], db, apply=True)
    with db.connect() as connection:
        assert connection.execute(text('SELECT count(*) FROM bridge_pilot_satellite_scene')).scalar_one() == 2
