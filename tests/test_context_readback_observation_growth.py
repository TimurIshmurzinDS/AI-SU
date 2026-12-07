import pytest
from scripts.verify_water_energy_dwh import observation_receipt_context


def test_later_station_import_does_not_invalidate_immutable_raster_context():
    result=observation_receipt_context({'fact_observation_count_before':100,'fact_observation_count_after':100},120)
    assert result['historical_ingestion_observation_count']==100
    assert result['current_observation_count']==120


def test_original_context_ingestion_must_not_change_instrument_count():
    with pytest.raises(ValueError,match='Original context ingestion'):
        observation_receipt_context({'fact_observation_count_before':100,'fact_observation_count_after':120},120)
