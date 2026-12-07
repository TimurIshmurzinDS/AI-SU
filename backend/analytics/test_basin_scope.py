import hashlib
import json
import pytest
from sqlalchemy import create_engine, text
from backend.analytics import basin_scope as module


def fixture_scope(tmp_path):
    folder=tmp_path/'data/assessment_context';folder.mkdir(parents=True)
    features={'type':'FeatureCollection','features':[]}
    boundary=tmp_path/'boundary.geojson';boundary.write_text(json.dumps(features))
    zones=tmp_path/'zones.geojson';zones.write_text(json.dumps(features))
    proof=lambda p:{'path':p.name,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
    manifest={'scope_id':module.KAZAKHSTAN_SCOPE,'scope_name':'Balkhash–Alakol Kazakhstan',
              'boundary':proof(boundary),'zones':{**proof(zones),'count':0},'canonical_members':[]}
    (folder/'balkhash-alakol-kz-scope.json').write_text(json.dumps(manifest),encoding='utf-8')
    return manifest


def test_explicit_scopes_and_unknown_rejected():
    assert module.config().scope_id==module.KAZAKHSTAN_SCOPE
    assert module.config(module.KAZAKHSTAN_SCOPE).basin_zone_id=='balkhash-alakol-kz-v1-basin'
    with pytest.raises(ValueError):module.config('../other')


def test_missing_new_scope_never_returns_old_archive(tmp_path):
    with pytest.raises(RuntimeError,match='unavailable'):
        module.load_scope(module.KAZAKHSTAN_SCOPE,root=tmp_path)


def test_verified_artifacts_and_no_fixed_193_count(tmp_path):
    expected=fixture_scope(tmp_path)
    assert module.load_scope(module.KAZAKHSTAN_SCOPE,root=tmp_path)==expected
    (tmp_path/'zones.geojson').write_text('{}')
    with pytest.raises(RuntimeError,match='checksum'):
        module.load_scope(module.KAZAKHSTAN_SCOPE,root=tmp_path)


def test_membership_reader_uses_requested_scope_not_old_bridge():
    from backend.analytics.basin_membership import resolve_scope
    db=create_engine('sqlite://')
    with db.begin() as c:
        c.execute(text('CREATE TABLE bridge_basin_scope_entity (scope_id text,entity_id text,boundary_sha256 text,membership_basis text,evidence json,metadata json)'))
        c.execute(text('CREATE TABLE dim_entity(entity_id text,entity_type text,canonical_name text)'))
        for scope,identifier in [('ili-balkhash-connected-v1','china'),(module.KAZAKHSTAN_SCOPE,'alakol')]:
            c.execute(text("INSERT INTO dim_entity VALUES (:id,'lake',:id)"),{'id':identifier})
            c.execute(text("INSERT INTO bridge_basin_scope_entity VALUES (:scope,:id,'boundary','SOURCE_ID','[]','{}')"),{'scope':scope,'id':identifier})
    result=resolve_scope(db,{'boundary':{'sha256':'boundary'}},scope_id=module.KAZAKHSTAN_SCOPE)
    assert [r['entity_id'] for r in result['canonical_members']]==['alakol']


def test_reference_query_is_scope_isolated(tmp_path,monkeypatch):
    from backend.analytics.basin_reference import basin_reference
    fixture_scope(tmp_path);monkeypatch.setattr(module,'ROOT',tmp_path)
    db=create_engine('sqlite://')
    with db.begin() as c:
        c.execute(text('CREATE TABLE reviewed_basin_reference_feature (scope_id text,reference_feature_id text,source_name text,source_feature_id text,feature_type text,geometry json,properties json,source_asset_id text,source_sha256 text,boundary_sha256 text,membership_method text)'))
        c.execute(text("INSERT INTO reviewed_basin_reference_feature VALUES ('ili-balkhash-connected-v1','old','HydroBASINS','1','subbasin_l7','{}','{}','a','sha','old','old')"))
    result=basin_reference(db,scope_id=module.KAZAKHSTAN_SCOPE)
    assert result['scope_id']==module.KAZAKHSTAN_SCOPE
    assert result['count']==0 and result['features']==[]


def test_legacy_only_products_do_not_ignore_explicit_new_scope(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.analytics import assessment_routes as routes
    app=FastAPI();app.include_router(routes.router);app.dependency_overrides[routes.get_current_user]=lambda:object()
    for endpoint in ['/assessment/basin-population','/assessment/basin-evidence-bundle?month=2024-01']:
        sep='&' if '?' in endpoint else '?'
        response=TestClient(app).get(endpoint+sep+'scope_id='+module.KAZAKHSTAN_SCOPE)
        assert response.json()['data']['status']=='unavailable_for_requested_scope'
        assert response.json()['data']['scope_id']==module.KAZAKHSTAN_SCOPE


def test_explicit_legacy_inventory_alias_retains_historical_scope(monkeypatch):
    from backend.analytics import assessment_routes as routes
    monkeypatch.setattr(routes,'full_basin_hpp_inventory',lambda **kwargs:kwargs)
    assert routes.inventory(scope='ili-balkhash-full')['data']['scope_id']==module.LEGACY_SCOPE
