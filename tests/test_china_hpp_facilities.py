from scripts.ingest_china_hpp_facilities import facility_rows


def test_facility_projection_preserves_source_status_and_never_promotes_approximate_coordinates():
    metadata={'capacity_mw_source_snapshot':38,'status_source_snapshot':'operating','technology_source_snapshot':'run-of-river',
              'gem_location_id':'L1','coordinate_candidate':{'coordinates':[81,43]},'location_accuracy_source':'approximate',
              'map_ready':False,'local_area_source_snapshot':'Area','source_wiki_url':'https://example.org',
              'source_excel_row':12,'status_asof_research':'2025-01-01','source_asset_id':'asset'}
    record={'mode':'NEW','row':{'entity_id':'new','metadata':metadata}}
    row=facility_rows([record,{'mode':'REUSE','row':{'entity_id':'old'}}])[0]
    assert row['capacity_mw']==38 and row['facility_status']=='operating'
    assert row['latitude'] is None and row['longitude'] is None and row['map_ready'] is False
    assert row['metadata']['source_row']==12
    exact=facility_rows([{**record,'row':{**record['row'],'metadata':{**metadata,'map_ready':True,'location_accuracy_source':'exact'}}}])[0]
    assert (exact['longitude'],exact['latitude'])==(81,43)
