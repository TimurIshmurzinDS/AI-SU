from scripts.bind_annual_flood_identities import resolve
def test_same_code_different_site_is_not_bound():
    station={'station_code':'14260','water_object':'р. Киши Алматы','station_name':'МП Медеу','canonical_entity_id':'station'}
    assert resolve({'station_code':'14260','station_label':'25. 14260. р. Киши Алматы – г. Алматы*'},station)is None
    assert resolve({'station_code':'14260','station_label':'25. 14260. р. Киши Алматы – МП Медеу*'},station)=='station'
