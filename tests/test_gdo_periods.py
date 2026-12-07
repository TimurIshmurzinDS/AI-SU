from scripts.build_gdo_spi_basin import source_period


def test_source_time_distinguishes_dekads_with_repeated_month_tags():
    tags={'time':'2024-02-11','35_START_PERIOD':'2024-02-01','36_END_PERIOD':'2024-02-29'}
    result=source_period(tags)
    assert result['period_start']=='2024-02-11'
    assert result['period_end']=='2024-02-20'
    assert result['source_period_start_tag']=='2024-02-01'
    assert source_period({**tags,'time':'2024-02-21'})['period_end']=='2024-02-29'
