import pytest
from scripts.audit_persona_cleaning import align_wind_header


def wind_header():
    return ('<thead><tr><th rowspan="3">station</th><th colspan="2">calm</th>'
            '<th colspan="18">direction</th></tr><tr><th rowspan="2">count</th>'
            '<th rowspan="2">percent</th>' + ''.join(f'<th colspan="2">D{i}</th>' for i in range(8))
            + '</tr><tr>' + '<th>P</th><th>S</th>' * 8 + '</tr></thead>')


def test_only_exact_source_defect_is_aligned():
    paths = align_wind_header('05_1', wind_header(), 19)
    assert len(paths) == 19
    assert paths[-1] == ['direction', 'D7', 'S']


def test_direction_and_statistic_can_have_same_label():
    paths = align_wind_header('05_1', wind_header().replace('D0', 'S'), 19)
    assert paths[4] == ['direction', 'S', 'S']


@pytest.mark.parametrize('table,html,width', [
    ('05_2', wind_header(), 19), ('05_1', wind_header(), 18),
    ('05_1', wind_header().replace('colspan="18"', 'colspan="20"'), 19),
    ('05_1', wind_header().replace('<th>P</th>', '<th colspan="2">P</th>', 1), 19),
])
def test_no_generic_truncation(table, html, width):
    with pytest.raises(ValueError):
        align_wind_header(table, html, width)
