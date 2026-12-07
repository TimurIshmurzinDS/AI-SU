from scripts.build_basin_climate import numeric_value,station_alias


def test_missing_and_zero_remain_distinct():
    assert numeric_value(None) is None
    assert numeric_value(' * ') is None
    assert numeric_value('') is None
    assert numeric_value('0')==0
    assert numeric_value(' -0.2 ')==-.2
    assert numeric_value('1,2')==1.2


def test_reviewed_alias_does_not_fuzzy_match_other_stations():
    assert station_alias('Аул N4')=='Аул №4'
    assert station_alias('Узынагаш')=='Узунагач'
    assert station_alias('Актогай')=='Актогай'
