from scripts.bind_annual_lake_post_alias import resolve
def test_alias_changes_waterbody_only_never_site_or_14911():
    aliases=[{'source_token':'Балкаш','canonical_token':'Балхаш'}]
    provider={'station_code':'14902','station_name':'ж.-д.ст.Мынарал','water_object':'оз.Балхаш','canonical_entity_id':'exact'}
    proof={'station_code':'14902','station_label':'Оз. Балкаш – ж.-д. ст. Мынарал'}
    assert resolve(proof,provider,aliases)=='exact'
    assert resolve({**proof,'station_label':'Оз. Балкаш – другой пост'},provider,aliases)is None
    assert resolve({**proof,'station_code':'14911'},{**provider,'station_code':'14911'},aliases)is None
