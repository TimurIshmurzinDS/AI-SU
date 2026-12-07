import pytest

from scripts.ingest_basin_continuation import drought_metrics, revision_metadata, flood_metrics


def test_scoped_assets_do_not_collide_and_changes_conflict():
    from scripts.ingest_basin_continuation import context_asset_id
    data={'scope_id':'balkhash-alakol-kz-v1','boundary_sha256':'boundary',
          'period_start':'2024-01-01','period_end':'2024-12-31'}
    artifact={'sha256':'a'*64,'role':'spi1-native-grid-basin-intersection',
              'period_start':'2024-01-01','period_end':'2024-01-10'}
    aid=context_asset_id('gdo',data,artifact)
    assert aid!=context_asset_id('gdo',{**data,'scope_id':'other'},artifact)
    assert aid==context_asset_id('gdo',data,{**artifact,'sha256':'b'*64})


def test_drought_keeps_negative_spi_and_missing_as_null():
    assert drought_metrics({'spi1_area_weighted_mean':-1.7,'valid_fraction':1,'valid_cells':5})['gdo_spi1_area_weighted_mean'] == (-1.7,'dimensionless')
    assert drought_metrics({'spi1_area_weighted_mean':None,'valid_fraction':0,'valid_cells':0})['gdo_spi1_area_weighted_mean'][0] is None
    with pytest.raises(ValueError):
        drought_metrics({'spi1_area_weighted_mean':0,'valid_fraction':0,'valid_cells':0})
    assert drought_metrics({'spi1_area_weighted_mean':1,'valid_fraction':1+2e-16,'valid_cells':5})['gdo_spi1_valid_fraction'][0]==1
    with pytest.raises(ValueError):drought_metrics({'spi1_area_weighted_mean':1,'valid_fraction':1.1,'valid_cells':5})


def test_revision_cannot_claim_changed_original_values_or_same_asset():
    data={'original_values_unchanged':True,'original_asset_id':'old'}
    assert revision_metadata(data,'new')['supersedes_asset_id']=='old'
    with pytest.raises(ValueError):revision_metadata(data,'old')
    with pytest.raises(ValueError):revision_metadata({**data,'original_values_unchanged':False},'new')


def test_flood_missing_is_distinct_from_observed_zero():
    row=dict(evaluable_pixels=0,source_footprint_fraction=1,evaluable_fraction=0,
             flood_any_area_km2_sampled=None,flood_fraction_of_evaluable=None,advisory_flagged_fraction=1)
    assert flood_metrics(row)['gfm_flood_any_area_km2_sampled'][0] is None
    assert flood_metrics({**row,'evaluable_pixels':10,'flood_any_area_km2_sampled':0,'flood_fraction_of_evaluable':0})['gfm_flood_any_area_km2_sampled'][0]==0
    with pytest.raises(ValueError):flood_metrics({**row,'flood_any_area_km2_sampled':0})
