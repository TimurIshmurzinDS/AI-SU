import json
from sqlalchemy import create_engine, text
from backend.analytics.basin_reference import basin_reference, SCOPE_ID


def test_context_requires_exact_scope_reference_and_boundary():
    db = create_engine('sqlite://')
    with db.begin() as c:
        c.execute(text('''CREATE TABLE reviewed_basin_reference_feature (
          scope_id TEXT, reference_feature_id TEXT, source_name TEXT, source_feature_id TEXT,
          feature_type TEXT, geometry JSON, properties JSON, source_asset_id TEXT,
          source_sha256 TEXT, boundary_sha256 TEXT, membership_method TEXT)'''))
        c.execute(text('''INSERT INTO reviewed_basin_reference_feature VALUES
          (:scope,'HydroBASINS:1','HydroBASINS','1','subbasin_l7',:geometry,'{}','raw','sha','current','connected')'''),
          {'scope': SCOPE_ID, 'geometry': json.dumps({'type':'Polygon','coordinates':[[[80,43],[81,43],[81,44],[80,43]]]})})
        c.execute(text('CREATE TABLE dim_document(asset_id TEXT,source_url TEXT,sha256 TEXT)'))
        c.execute(text("INSERT INTO dim_document VALUES('grid','https://example.org/grid','grid-sha')"))
        c.execute(text('''CREATE TABLE fact_basin_geoai_context (
          scope_id TEXT,reference_feature_id TEXT,metric TEXT,value_numeric REAL,unit TEXT,
          boundary_sha256 TEXT,metadata JSON,asset_id TEXT)'''))
        for metric in ('overture_place_count','intersecting_building_footprints'):
            c.execute(text("INSERT INTO fact_basin_geoai_context VALUES(:s,'HydroBASINS:1',:m,10,'source_records','current','{}','grid')"),{'s':SCOPE_ID,'m':metric})
        for scope, reference, boundary, metric in [
            (SCOPE_ID, 'HydroBASINS:1', 'current', 'good'),
            (SCOPE_ID, 'HydroBASINS:1', 'old', 'stale-boundary'),
            ('other-scope', 'HydroBASINS:1', 'current', 'other-scope'),
            (SCOPE_ID, 'HydroBASINS:2', 'current', 'other-zone'),
        ]:
            c.execute(text('INSERT INTO fact_basin_geoai_context VALUES(:s,:r,:m,1,"m",:b,\'{}\',"grid")'),
                      {'s':scope,'r':reference,'m':metric,'b':boundary})
    result = basin_reference(db, scope_id=SCOPE_ID, feature_type='subbasin_l7')
    assert result['status'] == 'ok'
    context = result['features'][0]['properties']['geoai_context']
    assert [row['metric'] for row in context] == ['good']
    assert result['features'][0]['properties']['geoai_context_projection']['selection_policy']=='WATER_ENERGY_DISPLAY_ON_MAP'
    assert context[0]['sha256'] == 'grid-sha'
    assert not result['features'][0]['properties'].get('canonical_entity_id')
    with db.begin() as c:
        for i in range(80):
            c.execute(text("INSERT INTO fact_basin_geoai_context VALUES(:s,'HydroBASINS:1',:m,1,'m','current',:metadata,'grid')"),
                      {'s':SCOPE_ID,'m':f'archive-{i:03}', 'metadata':json.dumps({'display_on_map':False})})
        c.execute(text("INSERT INTO fact_basin_geoai_context VALUES(:s,'HydroBASINS:1','latest',1,'m','current',:metadata,'grid')"),
                  {'s':SCOPE_ID,'metadata':json.dumps({'display_on_map':True,'period_start':'2023-01-01','period_end':'2023-12-31','dataset_label':'Source'})})
    result=basin_reference(db,scope_id=SCOPE_ID,feature_type='subbasin_l7')
    props=result['features'][0]['properties']
    assert [row['metric'] for row in props['geoai_context']]==['good','latest']
    assert props['geoai_context_projection']['visible_total_count']==2
    assert props['geoai_context_projection']['omitted_count']==0
    assert props['geoai_context'][1]['metadata']['period_end']=='2023-12-31'
    with db.begin() as c:
        for i in range(55):
            c.execute(text("INSERT INTO fact_basin_geoai_context VALUES(:s,'HydroBASINS:1',:m,1,'m','current','{}','grid')"),
                      {'s':SCOPE_ID,'m':f'visible-{i:03}'})
        c.execute(text("INSERT INTO reviewed_basin_reference_feature SELECT scope_id,'HydroBASINS:2',source_name,'2',feature_type,geometry,properties,source_asset_id,source_sha256,boundary_sha256,membership_method FROM reviewed_basin_reference_feature WHERE reference_feature_id='HydroBASINS:1'"))
    result=basin_reference(db,scope_id=SCOPE_ID,feature_type='subbasin_l7')
    first,second=[f['properties'] for f in result['features']]
    assert len(first['geoai_context'])==50
    assert first['geoai_context_projection']['visible_total_count']==57
    assert first['geoai_context_projection']['omitted_count']==7
    assert first['geoai_context_projection']['truncated'] is True
    assert [r['metric'] for r in second['geoai_context']]==['other-zone']
    assert second['geoai_context_projection']['omitted_count']==0
    db.dispose()
