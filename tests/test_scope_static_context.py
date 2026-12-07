import pytest
from scripts.ingest_scope_static_context import zone_rows, reference_id, metrics


def test_management_residual_is_not_a_hydrobasins_identity():
    assert reference_id('40701')=='HydroBASINS:40701'
    assert reference_id('scope:management-residual')=='scope:management-residual'


def test_partition_rows_cannot_silently_drop_or_repeat_zone():
    assert zone_rows([{'zone_id':'basin'},{'zone_id':'a'}],{'a'},'basin')==[{'zone_id':'a'}]
    with pytest.raises(ValueError):zone_rows([{'zone_id':'basin'},{'zone_id':'a'},{'zone_id':'a'}],{'a'},'basin')


def test_missing_landcover_is_not_zero_area():
    result=metrics('worldcover',{'valid_pixels':0,'valid_fraction':0,'class_grid_area_km2':{}})
    assert result['lc_80_sample_km2']==(None,'km2_sampled_300m')
