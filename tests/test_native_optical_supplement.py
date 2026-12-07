import pytest
from scripts.ingest_native_optical_supplement import sample_statistics,check_supplement

def test_tiny_sample_is_weighted_without_extrapolating_to_whole_zone():
    mean,fraction=sample_statistics([-.5,.5],[1,3],20000)
    assert mean==.25 and fraction==.0002
    for values,weights,area in [([0],[0],10),([0],[-1],10),([float('nan')],[1],10),([2],[1],10),([0],[11],10)]:
        with pytest.raises(ValueError):sample_statistics(values,weights,area)

def payload():
    return {'assets':[{'asset_id':'a'}],'records':[{'asset_id':'a','metric':metric,'reference_feature_id':'HydroBASINS:4070212600','metadata':{'native_pixel_count':8,'period_start':'2024-09-03','period_end':'2024-09-03'}} for metric in ['native_valid_sample_mndwi','native_valid_area_fraction']]}

def test_supplement_cannot_supersede_or_reuse_original_grid_metric():
    p=payload();check_supplement(p)
    p['records'][0]['metadata']['supersedes_asset_id']='old'
    with pytest.raises(ValueError):check_supplement(p)
    p=payload();p['records'][0]['metric']='mndwi_mean'
    with pytest.raises(ValueError):check_supplement(p)


def test_verify_existing_requires_exact_rows_and_document_without_writes(tmp_path):
    from sqlalchemy import create_engine, text, event
    from scripts.ingest_basin_geoai_context import ingest
    from scripts.ingest_native_optical_supplement import verify_existing
    import hashlib

    db=create_engine('sqlite://')
    with db.begin() as c:
        c.execute(text('CREATE TABLE dim_source(source_id TEXT PRIMARY KEY,source_name TEXT UNIQUE,source_type TEXT,base_url TEXT,metadata JSON)'))
        c.execute(text('CREATE TABLE dim_document(asset_id TEXT PRIMARY KEY,source_id TEXT,original_filename TEXT,source_url TEXT,detected_format TEXT,sha256 TEXT,bronze_path TEXT,metadata JSON)'))
        c.execute(text('CREATE TABLE reviewed_basin_reference_feature(scope_id TEXT,reference_feature_id TEXT,boundary_sha256 TEXT,PRIMARY KEY(scope_id,reference_feature_id))'))
        c.execute(text("INSERT INTO reviewed_basin_reference_feature VALUES('scope','HydroBASINS:4070212600','boundary')"))
    artifact=tmp_path/'tiny.tif';artifact.write_bytes(b'fixture')
    p=payload();p.update(scope_id='scope',boundary_sha256='boundary')
    p['assets'][0].update(path='tiny.tif',sha256=hashlib.sha256(artifact.read_bytes()).hexdigest(),source_url='https://example.org',metadata={})
    for r in p['records']:r.update(value_numeric=.01,unit='fraction' if r['metric'].endswith('fraction') else 'dimensionless')
    ingest(p,db,root=tmp_path,apply=True)
    writes=[]
    def capture(conn,cursor,statement,parameters,context,executemany):
        if statement.lstrip().split()[0].upper() in {'INSERT','UPDATE','DELETE','CREATE','DROP','ALTER'}:writes.append(statement)
    event.listen(db,'before_cursor_execute',capture)
    assert verify_existing(p,db)['context_rows_exactly_compared']==2
    assert writes==[]
    with db.begin() as c:c.execute(text("UPDATE dim_document SET sha256='changed'"))
    with pytest.raises(ValueError,match='Document'):verify_existing(p,db)
    with db.begin() as c:
        c.execute(text('UPDATE dim_document SET sha256=:sha'),{'sha':p['assets'][0]['sha256']})
        c.execute(text("DELETE FROM fact_basin_geoai_context WHERE metric='native_valid_area_fraction'"))
    with pytest.raises(ValueError,match='Context'):verify_existing(p,db)
