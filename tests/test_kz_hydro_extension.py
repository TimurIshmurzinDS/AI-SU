from scripts.ingest_kazhydromet_hydro_archive import observation_payload

def row(status):
    return {'scope_status':status,'station_code':'14917','parameter':'water_level','date':'2020-01-01',
            'unit':'cm','datum':'local_station_zero','value':'0','canonical_entity_id':'station','source_value':'0'}

def test_new_management_scope_does_not_relabel_original_connected_membership():
    assert observation_payload(row('REVIEWED_WATER_MANAGEMENT_BASIN'),{'water_level':'p'},'b') is None
    new=observation_payload(row('REVIEWED_WATER_MANAGEMENT_BASIN'),{'water_level':'p'},'b',reviewed_scope='balkhash-alakol-kz-v1')
    old=observation_payload(row('REVIEWED_CONNECTED_DRAINAGE'),{'water_level':'p'},'a')
    assert new['canonical_fact_id']==old['canonical_fact_id']
    assert new['value_numeric']==0
    assert new['canonical_metadata']['scope_membership']=='OFFICIAL_PROVIDER_WATER_MANAGEMENT_BASIN_ASSIGNMENT'
    assert old['canonical_metadata']['scope_membership']=='EXACT_PROVIDER_CODE_IN_REVIEWED_CONNECTED_DRAINAGE'

def test_management_scope_never_admits_unreviewed_row():
    assert observation_payload(row('ADMINISTRATIVE_BASIN_MEMBERSHIP_ONLY_UNRESOLVED'),{'water_level':'p'},'b',reviewed_scope='balkhash-alakol-kz-v1') is None
