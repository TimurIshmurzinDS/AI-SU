import pytest

from backend.analytics.reviewed_attribution import verify_fingerprint


def test_exact_source_fingerprint_required():
    row={'station_entity_id':'old','year':2024,'source_name':'KEGOC','source_asset_id':'asset',
         'source_table_id':'table','source_row':45,'generation_value':16.26,'generation_unit':'million_kWh','metadata':{'raw_name':'HPP-1'}}
    proposal={**row,'raw_name':'HPP-1','target_entity_id':'new'}
    verify_fingerprint(row,proposal)
    for key,value in [('generation_value',16.27),('generation_unit','MWh'),('source_row',46),('source_asset_id','different'),('station_entity_id','other')]:
        with pytest.raises(ValueError): verify_fingerprint({**row,key:value},proposal)
    with pytest.raises(ValueError): verify_fingerprint({**row,'metadata':{'raw_name':'HPP-2'}},proposal)
