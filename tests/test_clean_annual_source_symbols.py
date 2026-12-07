from scripts.clean_annual_source_symbols import classify


def test_known_condition_never_becomes_measured_zero():
    result = classify('прмз', {'прмз': {'meaning': 'промерзание', 'page': 5}})
    assert result['condition_code'] == 'прмз'
    assert result['value_numeric'] is None


def test_no_definition_means_no_inferred_condition():
    assert classify('нб', {}) is None
    assert classify('6.30_2.42', {'прмз': {'meaning': 'промерзание'}}) is None


def test_dash_and_uninterpreted_flags_keep_unknown_numeric_value():
    result = classify('- &', {'-': {'meaning': 'отсутствие сведений', 'page': 6}})
    assert result['status'] == 'SOURCE_MISSING_WITH_UNINTERPRETED_MARKERS'
    assert result['value_numeric'] is None and result['remaining_marker'] == '&'
