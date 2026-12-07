import json
import sqlite3
import pytest
from scripts.package_basin_dwh_snapshot import export_rows


def test_package_database_closes_handle_before_atomic_publish(tmp_path):
    from scripts.package_basin_dwh_snapshot import package_database
    partial=tmp_path/'pending.gpkg'
    with package_database(partial) as db:
        db.execute('CREATE TABLE proof(value INTEGER)')
        db.execute('INSERT INTO proof VALUES (1)')
        db.commit()
    with pytest.raises(sqlite3.ProgrammingError):
        db.execute('SELECT 1')
    partial.replace(tmp_path/'published.gpkg')


def database():
    db=sqlite3.connect(':memory:')
    db.execute('CREATE TABLE gpkg_contents(table_name TEXT,data_type TEXT,identifier TEXT,description TEXT,last_change TEXT)')
    return db


def test_export_preserves_null_zero_nested_provenance_and_unicode():
    rows=[{'id':'а','value':None,'metadata':{'flag':'missing','source':['A',3]}},{'id':'b','value':0.0,'metadata':{'flag':'valid'}}]
    with database() as db:
        receipt=export_rows(db,'context',iter(rows),lambda r:r['id'])
        assert receipt['rows']==2 and receipt['exact_readback']
        assert [json.loads(r[0])for r in db.execute('SELECT payload_json FROM context ORDER BY fid')]==rows
        assert db.execute('SELECT data_type FROM gpkg_contents').fetchone()[0]=='attributes'


def test_duplicate_canonical_keys_fail_instead_of_silently_replacing():
    with database() as db,pytest.raises(sqlite3.IntegrityError):
        export_rows(db,'context',[{'id':'a','value':1},{'id':'a','value':2}],lambda r:r['id'])
