from scripts.audit_persona_physical_consistency import check_values


def test_rounding_of_three_precipitation_totals_is_tolerated():
    assert not check_values({'precipitation_day_sum': 0.1, 'precipitation_night_sum': 0.2, 'precipitation_sum': 0.3})


def test_contradicting_sum_and_extremes_are_flagged_without_repair():
    values = {'precipitation_day_sum': 2, 'precipitation_night_sum': 3, 'precipitation_sum': 10,
              'air_temperature_absolute_minimum': 4, 'air_temperature_mean': 1}
    issues = check_values(values)
    assert {issue['rule'] for issue in issues} == {'PRECIPITATION_COMPONENT_SUM', 'TEMPERATURE_STATISTIC_ORDER'}
    assert values['precipitation_sum'] == 10


def test_missing_values_are_not_substituted_with_zero():
    assert not check_values({'precipitation_day_sum': None, 'precipitation_night_sum': 3, 'precipitation_sum': 10})
