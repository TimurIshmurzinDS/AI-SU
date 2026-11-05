from backend.analytics.basin_satellite_evidence import append_basin_satellite_evidence


def test_only_selected_sources_exposed_and_no_private_paths():
    class Reader:
        def rows(self,name,sql,params,**kwargs):
            assert ':id' in sql and params['id']=='entity' and params['limit']==201
            return [{'job_id':'job','month':'2026-09','reference_feature_id':'HydroLAKES:135','metadata_json':{
                'period_start':'2026-09-01','period_end':'2026-09-30','archive_path':'C:/secret',
                'published_month':{'water_area_km2':1,'valid_pixel_fraction':.9},
                'selected_sources':[{'scene_id':'used','source_url':'https://example.org/used','selected_pixels':10,'metadata_sha256':'hash'}]}}]
    d={'records':[],'sources':[],'relations':[]}
    append_basin_satellite_evidence(Reader(),d,'entity')
    assert d['records'][0]['value']==1
    assert 'COMPUTED_UNVALIDATED' in d['records'][0]['limitations']
    assert len(d['relations'])==1 and d['relations'][0]['predicate']=='DERIVED_FROM'
    assert 'C:/secret' not in str(d)
