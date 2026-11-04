import pytest

from scripts.fetch_assessment_context import normalize_series


def fixture():
    return [{'pages': 1, 'total': 2}, [
        {'countryiso3code': 'KAZ', 'date': '2024', 'value': 100,
         'indicator': {'id': 'SP.POP.TOTL', 'value': 'Population, total'}},
        {'countryiso3code': 'KAZ', 'date': '2025', 'value': None,
         'indicator': {'id': 'SP.POP.TOTL', 'value': 'Population, total'}},
    ]]


def test_context_keeps_missing_values_and_national_scope():
    result = normalize_series(fixture(), 'SP.POP.TOTL', 'people')
    assert result[1]['value'] is None
    assert result[0]['scope'] == 'NATIONAL_CONTEXT_ONLY'
    assert result[0]['unit'] == 'people'


def test_wrong_country_indicator_and_pagination_fail_closed():
    for field, value in [('countryiso3code', 'USA'), ('indicator', {'id': 'WRONG'}), ('value', float('inf'))]:
        data = fixture()
        data[1][0][field] = value
        with pytest.raises(ValueError):
            normalize_series(data, 'SP.POP.TOTL', 'people')
    data = fixture()
    data[0]['pages'] = 2
    with pytest.raises(ValueError):
        normalize_series(data, 'SP.POP.TOTL', 'people')
