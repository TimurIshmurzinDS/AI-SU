import pytest

from backend.analytics.energy_units import normalize_energy_quantity


@pytest.mark.parametrize('value,unit,kind,expected,target', [
    (60000, 'kW', 'power', 60, 'MW'), (60, 'MW', 'power', 60, 'MW'),
    (60, 'million_kWh', 'energy', 60000, 'MWh'),
    (60000, 'kWh', 'energy', 60, 'MWh'), (60, 'GWh', 'energy', 60000, 'MWh'),
    (0, 'MWh', 'energy', 0, 'MWh'),
])
def test_confirmed_unit_conversion_preserves_original(value, unit, kind, expected, target):
    result = normalize_energy_quantity(value, unit, kind)
    assert result['value'] == expected
    assert result['unit'] == target
    assert result['raw_value'] == value
    assert result['raw_unit'] == unit
    assert result['status'] == 'CONVERTED'


def test_unknown_scale_never_becomes_physical_energy():
    for unit in [None, '', 'SOURCE_REFERENCE_SCALE_UNSPECIFIED']:
        result = normalize_energy_quantity(60000, unit, 'energy')
        assert result['value'] is None
        assert result['factor'] is None
        assert result['status'] == 'UNIT_UNSPECIFIED'


@pytest.mark.parametrize('value,unit,kind', [
    (60,'MWh','power'), (60,'MW','energy'), (float('nan'),'kW','power'),
    (float('inf'),'MW','power'), (-1,'MW','power'), (True,'MW','power'),
    (1,'kWh','unknown'),
])
def test_incompatible_dimensions_and_invalid_values_rejected(value, unit, kind):
    with pytest.raises(ValueError):
        normalize_energy_quantity(value, unit, kind)
