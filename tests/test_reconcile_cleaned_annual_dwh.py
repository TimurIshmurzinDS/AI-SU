from scripts.reconcile_cleaned_annual_dwh import comparison


def test_absence_does_not_become_zero_or_numeric_match():
    assert comparison(None, 'cm', []) == 'SOURCE_ONLY_MISSING'
    assert comparison(0, 'cm', []) == 'SOURCE_ONLY_NUMERIC'
    assert comparison(0, 'cm', [{'value': None, 'unit': 'cm'}]) == 'SOURCE_NUMERIC_DWH_MISSING'


def test_units_and_conflicts_prevent_false_match():
    assert comparison(1, 'cm', [{'value': 1, 'unit': 'm'}]) == 'UNIT_CONFLICT'
    assert comparison(1, 'cm', [{'value': 1, 'unit': 'cm'}, {'value': 2, 'unit': 'cm'}]) == 'DWH_CONFLICT'


def test_decimal_numeric_match_is_separate_from_missing_match():
    assert comparison(1.0, 'cm', [{'value': 1, 'unit': 'cm'}]) == 'NUMERIC_MATCH'
    assert comparison(None, 'cm', [{'value': None, 'unit': 'cm'}]) == 'BOTH_SOURCE_MISSING'
    assert comparison(None, 'cm', [{'value': 0, 'unit': 'cm'}]) == 'SOURCE_MISSING_DWH_NUMERIC'


def test_unparsed_token_is_not_claimed_to_be_missing_in_source():
    assert comparison(None, 'm3/s', [{'value': 6.3, 'unit': 'm3/s'}], source_status='UNPARSED_TOKEN') == 'SOURCE_UNPARSED_REQUIRES_REVIEW'
