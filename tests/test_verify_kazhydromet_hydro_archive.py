import pytest
from sqlalchemy import event
import importlib.util
from pathlib import Path
spec=importlib.util.spec_from_file_location('hydro_test_fixture',Path(__file__).with_name('test_ingest_kazhydromet_hydro_archive.py'))
fixtures=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixtures)
db,row,DOCS=fixtures.db,fixtures.row,fixtures.DOCS
from scripts.ingest_kazhydromet_hydro_archive import ingest
from scripts.verify_kazhydromet_hydro_archive import verify_database


def test_historical_registry_alias_must_match_original_fingerprint(tmp_path):
    import json
    from scripts.verify_kazhydromet_hydro_archive import verified_inputs
    registry=tmp_path/'registry.jsonl';registry.write_text('changed')
    manifest=tmp_path/'manifest.json'
    manifest.write_text(json.dumps({'provenance_inputs':[{'path':'AI-For-Energy-parser/storage/canonical/entities.jsonl','sha256':'a'*64,'role':'unique_canonical_provider_codes'}]}))
    with pytest.raises(ValueError,match='Historical registry'):
        verified_inputs(manifest,registry)


def test_exact_null_and_zero_readback_without_writes(db):
    engine, tables = db
    rows = [row(), row('', '2024-01-02')]
    with engine.begin() as c:ingest(c, DOCS, iter(rows), 'boundary')
    writes = []
    def capture(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().split()[0].upper() in {'INSERT','UPDATE','DELETE','CREATE','DROP','ALTER'}:writes.append(statement)
    event.listen(engine, 'before_cursor_execute', capture)
    with engine.connect() as c:result=verify_database(c,DOCS,iter(rows),'boundary',batch_size=1)
    assert result['verified_observations']==2
    assert result['verified_provenance']==2
    assert result['source_null_rows']==1
    assert writes==[]


@pytest.mark.parametrize('failure',['value','missing','null','provenance'])
def test_altered_or_missing_persisted_evidence_fails(db,failure):
    engine,tables=db
    rows=[row(),row('', '2024-01-02')]
    with engine.begin() as c:
        ingest(c,DOCS,iter(rows),'boundary')
        fact=tables.tables['fact_observation'];proof=tables.tables['fact_provenance']
        if failure=='missing':c.execute(fact.delete())
        elif failure=='provenance':c.execute(proof.update().values(metadata={}))
        elif failure=='value':c.execute(fact.update().values(value_numeric=123))
        else:c.execute(fact.update().where(fact.c.value_numeric.is_(None)).values(value_numeric=0))
    with engine.connect() as c:
        with pytest.raises(ValueError):verify_database(c,DOCS,iter(rows),'boundary')
