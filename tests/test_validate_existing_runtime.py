import pytest
from sqlalchemy import create_engine,text
from scripts.validate_existing_runtime import validate_schema


def test_active_runtime_requires_residual_and_matching_boundary(monkeypatch):
    from scripts.validate_existing_runtime import validate_active_scope
    from backend.analytics import basin_scope
    monkeypatch.setattr(basin_scope,'load_scope',lambda _: {'boundary':{'sha256':'reviewed'},'zones':{'count':2}})
    engine=create_engine('sqlite://')
    with engine.begin() as c:
        c.execute(text('CREATE TABLE reviewed_basin_reference_feature(scope_id text,feature_type text,boundary_sha256 text)'))
        c.execute(text('INSERT INTO reviewed_basin_reference_feature VALUES (:scope,:type,:sha)'),
                  [{'scope':basin_scope.KAZAKHSTAN_SCOPE,'type':kind,'sha':'reviewed'} for kind in ['subbasin_l7','management_residual']])
        assert validate_active_scope(c)['analysis_zones']==2
        c.execute(text("UPDATE reviewed_basin_reference_feature SET boundary_sha256='stale' WHERE feature_type='management_residual'"))
        with pytest.raises(ValueError,match='Active Kazakhstan'):validate_active_scope(c)


def test_reviewed_scope_validation_does_not_sum_other_publications():
    from scripts.validate_existing_runtime import validate_legacy_zones
    engine=create_engine('sqlite://')
    with engine.begin() as c:
        c.execute(text('CREATE TABLE reviewed_basin_reference_feature(scope_id text,feature_type text)'))
        c.execute(text('INSERT INTO reviewed_basin_reference_feature VALUES (:scope,:type)'),
                  [{'scope':'ili-balkhash-connected-v1','type':'subbasin_l7'}]*193+
                  [{'scope':'balkhash-alakol-kz-v1','type':'subbasin_l7'}]*217)
        assert validate_legacy_zones(c)==193
        c.execute(text("DELETE FROM reviewed_basin_reference_feature WHERE scope_id='ili-balkhash-connected-v1'"))
        with pytest.raises(ValueError,match='193'):validate_legacy_zones(c)

def test_existing_schema_validation_is_read_only_and_rejects_missing_columns():
    engine=create_engine('sqlite://')
    with engine.begin() as c:
        c.execute(text('create table records (id text primary key, value real)'))
        c.execute(text("insert into records values ('original',3)"))
    assert validate_schema(engine,{'records':{'id','value'}})==['records']
    with pytest.raises(ValueError,match='missing columns'):validate_schema(engine,{'records':{'id','provenance'}})
    with pytest.raises(ValueError,match='missing table'):validate_schema(engine,{'missing':{'id'}})
    with engine.connect() as c:assert c.execute(text('select count(*) from records')).scalar_one()==1
