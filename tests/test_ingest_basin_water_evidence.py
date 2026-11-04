import copy
import hashlib
import json

import pytest
from sqlalchemy import create_engine, text, inspect

from scripts.ingest_basin_water_evidence import ingest


@pytest.fixture
def sample(tmp_path):
    raw = tmp_path / 'source.pdf'
    raw.write_bytes(b'archived source')
    source = dict(source_id='s', url='https://www.kazhydromet.kz/source.pdf', sha256=hashlib.sha256(raw.read_bytes()).hexdigest(), local_path='source.pdf', retrieved_at='2026-11-04T09:00:00+00:00', publisher='Kazhydromet', document_title='Annual report', metadata_json={})
    fact = dict(evidence_id='f', entity_id='lake', metric='water_level', value_numeric=341.77, unit='m_Baltic', period_start='2023-01-01', period_end='2023-01-31', temporal_resolution='MONTHLY_MEAN', spatial_scope='WHOLE_WATERBODY', evidence_basis='OFFICIAL_HYDROLOGICAL_REPORT', source_id='s', source_locator='PDF p363 table2.5', metadata_json={})
    engine = create_engine('sqlite://')
    with engine.begin() as c:
        c.execute(text('CREATE TABLE dim_entity (entity_id TEXT PRIMARY KEY)'))
        c.execute(text("INSERT INTO dim_entity VALUES ('lake')"))
    return dict(sources=[source], facts=[fact]), engine, tmp_path


def test_dry_run_and_idempotent_apply(sample):
    p, e, root = sample
    assert ingest(p,e,root=root)['facts'] == 1
    assert 'fact_basin_water_resource' not in inspect(e).get_table_names()
    ingest(p,e,root=root,apply=True)
    assert ingest(p,e,root=root,apply=True)['inserted_facts'] == 0
    with e.connect() as c:
        assert c.execute(text('select value_numeric from fact_basin_water_resource')).scalar() == 341.77


@pytest.mark.parametrize('field,value', [('unit','cm'), ('value_numeric',float('nan')), ('entity_id','missing'), ('period_end','2023-02-01'), ('source_id','missing'), ('unknown','field')])
def test_invalid_facts_fail_closed(sample, field, value):
    p,e,root=sample
    p['facts'][0][field]=value
    with pytest.raises(ValueError): ingest(p,e,root=root,apply=True)
    assert 'fact_basin_water_resource' not in inspect(e).get_table_names()


def test_archive_integrity(sample):
    p,e,root=sample
    (root/'source.pdf').write_bytes(b'changed')
    with pytest.raises(ValueError, match='checksum'): ingest(p,e,root=root)


def test_immutable_existing_evidence(sample):
    p,e,root=sample
    ingest(p,e,root=root,apply=True)
    p['facts'][0]['value_numeric']=342
    with pytest.raises(ValueError, match='immutable'): ingest(p,e,root=root,apply=True)


def test_unsafe_path(sample):
    p,e,root=sample
    p['sources'][0]['local_path']='../source.pdf'
    with pytest.raises(ValueError, match='path'): ingest(p,e,root=root)
