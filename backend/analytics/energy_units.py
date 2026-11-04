"""Physical unit conversion, distinct from statistically inferred scale repair."""
from __future__ import annotations
import math
from numbers import Real

_FACTORS = {
    'power': {'W': 1e-6, 'kW': .001, 'MW': 1., 'GW': 1000.},
    'energy': {'Wh': 1e-6, 'kWh': .001, 'MWh': 1., 'GWh': 1000.,
               'million_kWh': 1000., 'thousand_kWh': 1.},
}


def normalize_energy_quantity(value, unit, quantity):
    if quantity not in _FACTORS:
        raise ValueError('quantity must be power or energy')
    if value is not None and (isinstance(value, bool) or not isinstance(value, Real)):
        raise ValueError('value must be a finite nonnegative number')
    try:
        numeric = float(value) if value is not None else None
    except (OverflowError, ValueError) as exc:
        raise ValueError('value must be finite') from exc
    if numeric is not None and (not math.isfinite(numeric) or numeric < 0):
        raise ValueError('value must be a finite nonnegative number')
    target = 'MW' if quantity == 'power' else 'MWh'
    result = {'raw_value': value, 'raw_unit': unit, 'quantity': quantity,
              'value': None, 'unit': target, 'factor': None, 'status': 'UNIT_UNSPECIFIED',
              'method': 'explicit-source-unit-to-SI/v1'}
    if unit in (None, '', 'SOURCE_REFERENCE_SCALE_UNSPECIFIED'):
        return result
    if not isinstance(unit, str) or unit not in _FACTORS[quantity]:
        raise ValueError(f'Unsupported or dimensionally incompatible {quantity} unit: {unit}')
    result['factor'] = _FACTORS[quantity][unit]
    if numeric is None:
        result['status'] = 'VALUE_MISSING'
        return result
    converted = numeric * result['factor']
    if not math.isfinite(converted):
        raise ValueError('Converted value exceeds finite numeric range')
    result.update(value=converted, status='CONVERTED')
    return result


def normalization_audit():
    from .assessment_evidence import _Reader, _base
    from .service import engine
    eng = engine()
    try:
        reader = _Reader(eng)
        periods = reader.rows('scale_audit', '''SELECT year,quarter,row_count,
            median_raw_value,matched_station_count,normalization_factor,
            normalization_status,scale_shift_confidence
            FROM vw_hydropower_generation_scale_audit ORDER BY year,quarter LIMIT 201''')
        examples = reader.rows('scale_examples', '''SELECT e.canonical_name,f.station_entity_id,
            f.year,f.quarter,f.generation_value_raw,f.generation_value,f.generation_unit,
            f.generation_value_normalized,f.generation_normalization_factor,
            f.generation_normalization_status,f.generation_reference_unit,
            f.source_name,f.source_sheet,f.source_row,f.source_column
            FROM vw_hydropower_generation_normalized f
            JOIN dim_entity e ON e.entity_id=f.station_entity_id
            WHERE f.generation_normalization_factor <> 1
            ORDER BY f.generation_value DESC,f.station_entity_id,f.year,f.quarter LIMIT 20''')
        return {**_base(), 'status': 'partial' if reader.unavailable else 'ok',
                'target_units': {'power': 'MW', 'energy': 'MWh'},
                'periods': periods, 'examples': examples,
                'unavailable_sections': reader.unavailable,
                'limitations': [
                    'Inferred scale correction is not a confirmed physical unit conversion.',
                    'Quarterly source headers omit energy units; normalized reference values must not be labelled MW or MWh.',
                    'MW is power; MWh is energy. Converting energy to average power requires a verified duration.',
                    'Original values are preserved; source MW capacity is not divided by 1000.',
                ]}
    finally:
        eng.dispose()
