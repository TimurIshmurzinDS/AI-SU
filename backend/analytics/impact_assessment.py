"""Explicit-input scenario arithmetic, never a causal impact estimator.

Registry generation and tariffs with unresolved units must not be passed as
physical quantities. Caller-provided evidence is attribution, not independently
verified source content. This module performs no network or database operations.
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import date
from typing import Any

MODEL_VERSION = 'impact-scenario-v1'
ENERGY_FACTORS = {'kWh': 1, 'MWh': 1000, 'GWh': 1000000}
CURRENCIES = {'KZT', 'USD', 'EUR'}
NUMERIC_FIELDS = ('baseline_generation', 'scenario_generation', 'tariff_value', 'recorded_workplaces', 'exposed_population')
DATE_FIELDS = ('period_start', 'period_end', 'baseline_period_start', 'baseline_period_end', 'scenario_period_start', 'scenario_period_end', 'tariff_period_start', 'tariff_period_end', 'workforce_observed_at')


def assess_impacts(payload: dict) -> dict:
    """Assess supported outcomes; missing evidence yields gaps, invalid data raises.

    Energy fields: baseline_generation/scenario_generation, generation_unit,
    period_start/period_end. Optional baseline/scenario_period_start/end must
    equal the shared comparison period. Value fields: tariff_value, tariff_unit
    (currency/kWh), currency, tariff_period_start/end matching the shared period
    or an explicit tariff_period_assumption. Social fields: recorded_workplaces,
    workplace_semantics, workforce_observed_at, exposed_population,
    exposure_method. Evidence maps each numeric field to a source_id plus
    source_locator, or to a nonempty assumption. entity_id is opaque metadata;
    the API must resolve and authorize the entity independently.
    """
    if not isinstance(payload, dict):
        raise ValueError('payload must be an object')
    allowed_fields = set(NUMERIC_FIELDS) | set(DATE_FIELDS) | {
        'entity_id', 'generation_unit', 'tariff_unit', 'currency',
        'workplace_semantics', 'exposure_method', 'evidence', 'tariff_period_assumption',
    }
    if set(payload) - allowed_fields:
        raise ValueError('Unsupported impact input fields: ' + ', '.join(sorted(map(str, set(payload) - allowed_fields))))
    entity_id = payload.get('entity_id')
    if entity_id is not None and (not isinstance(entity_id, str) or not entity_id.strip() or len(entity_id) > 256):
        raise ValueError('entity_id must be a nonempty string of at most 256 characters')
    evidence = payload.get('evidence', {})
    if not isinstance(evidence, dict):
        raise ValueError('evidence must be an object')
    if set(evidence) - set(NUMERIC_FIELDS):
        raise ValueError('evidence must reference supported numeric input fields')
    for key, reference in evidence.items():
        if not isinstance(key, str) or not isinstance(reference, dict):
            raise ValueError('evidence entries must be objects keyed by field')
        if set(reference) - {'source_id', 'source_locator', 'assumption'}:
            raise ValueError(f'Unsupported evidence fields for {key}')
        for field in ('source_id', 'source_locator', 'assumption'):
            if field in reference and (not isinstance(reference[field], str) or not reference[field].strip()):
                raise ValueError(f'evidence.{key}.{field} must be a nonempty string')
    for field in NUMERIC_FIELDS:
        value = payload.get(field)
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f'{field} must be a finite nonnegative number')
        try:
            valid = math.isfinite(value) and value >= 0
        except OverflowError:
            valid = False
        if not valid:
            raise ValueError(f'{field} must be a finite nonnegative number')
        if field in ('recorded_workplaces', 'exposed_population') and value != int(value):
            raise ValueError(f'{field} must be an integer count')
    dates = {}
    for field in DATE_FIELDS:
        if payload.get(field) is not None:
            value = payload[field]
            try:
                parsed = date.fromisoformat(value)
                if not isinstance(value, str) or parsed.isoformat() != value:
                    raise ValueError()
            except (TypeError, ValueError):
                raise ValueError(f'{field} must be an ISO YYYY-MM-DD date') from None
            dates[field] = parsed
    for prefix in ('', 'baseline_', 'scenario_', 'tariff_'):
        start, end = prefix + 'period_start', prefix + 'period_end'
        if start in dates and end in dates and dates[start] > dates[end]:
            raise ValueError(f'{start} must not be after {end}')
        if prefix:
            for suffix in ('period_start', 'period_end'):
                if prefix + suffix in dates and dates.get(suffix) != dates[prefix + suffix]:
                    raise ValueError('baseline, scenario and tariff periods must match the explicit shared period')
    period_assumption = payload.get('tariff_period_assumption')
    if period_assumption is not None and (not isinstance(period_assumption, str) or not period_assumption.strip()):
        raise ValueError('tariff_period_assumption must be a nonempty string')
    for field, allowed in (
        ('generation_unit', ENERGY_FACTORS), ('currency', CURRENCIES),
        ('tariff_unit', {f'{c}/kWh' for c in CURRENCIES}),
        ('workplace_semantics', {'SOURCE_WORKPLACES_NOT_VERIFIED_EMPLOYEE_HEADCOUNT', 'RECORDED_WORKPLACES'}),
        ('exposure_method', {'USER_DEFINED_SCENARIO'}),
    ):
        if payload.get(field) is not None and (not isinstance(payload[field], str) or payload[field] not in allowed):
            raise ValueError(f'unsupported {field}')
    if payload.get('currency') and payload.get('tariff_unit') and payload['tariff_unit'] != payload['currency'] + '/kWh':
        raise ValueError('tariff currency must match output currency; no exchange rate is assumed')
    try:
        serialized = json.dumps(payload, sort_keys=True, allow_nan=False, ensure_ascii=False, separators=(',', ':'))
    except (TypeError, ValueError, OverflowError):
        raise ValueError('payload must contain finite JSON-serializable data') from None

    gaps: list[dict[str, str]] = []
    assumptions = []
    provenance = []

    def gap(field: str, reason: str) -> None:
        item = {'field': field, 'reason': reason}
        if item not in gaps:
            gaps.append(item)

    def require(fields: tuple[str, ...]) -> bool:
        ready = True
        for field in fields:
            if payload.get(field) is None:
                gap(field, 'Explicit input required; no value or unit is inferred.')
                ready = False
            elif field in NUMERIC_FIELDS:
                ref = evidence.get(field, {})
                if ref.get('assumption'):
                    item = {'field': field, 'assumption': ref['assumption']}
                    if item not in assumptions:
                        assumptions.append(item)
                elif ref.get('source_id') and ref.get('source_locator'):
                    item = {'field': field, 'source_id': ref['source_id'], 'source_locator': ref['source_locator']}
                    if item not in provenance:
                        provenance.append(item)
                else:
                    gap(field + '.evidence', 'Source ID and locator, or an explicit assumption, required.')
                    ready = False
        return ready

    outcomes: dict[str, Any] = {}
    energy_requested = any(payload.get(f) is not None for f in ('baseline_generation', 'scenario_generation', 'tariff_value'))
    if energy_requested:
        energy_ready = require(('baseline_generation', 'scenario_generation', 'generation_unit', 'period_start', 'period_end'))
        if energy_ready:
            baseline, proposed = payload['baseline_generation'], payload['scenario_generation']
            delta = proposed - baseline
            outcomes['generation_change'] = {
                'value': delta, 'unit': payload['generation_unit'],
                'percent': (delta / baseline * 100) if baseline else None,
                'formula': 'scenario_generation - baseline_generation',
                'input_refs': ['baseline_generation', 'scenario_generation'],
            }
        else:
            outcomes['generation_change'] = {'value': None, 'status': 'INSUFFICIENT_EVIDENCE'}
        if payload.get('tariff_value') is not None or payload.get('tariff_unit') is not None:
            price_ready = require(('tariff_value', 'tariff_unit', 'currency'))
            tariff_period_ready = 'tariff_period_start' in dates and 'tariff_period_end' in dates
            if not tariff_period_ready:
                if period_assumption:
                    assumptions.append({'field': 'tariff_period_assumption', 'assumption': period_assumption})
                else:
                    gap('tariff_period', 'Matching tariff period or explicit period applicability assumption required.')
                    price_ready = False
            if energy_ready and price_ready:
                factor = ENERGY_FACTORS[payload['generation_unit']] * payload['tariff_value']
                before, after = payload['baseline_generation'] * factor, payload['scenario_generation'] * factor
                outcomes['gross_energy_value'] = {
                    'baseline': before, 'scenario': after, 'change': after - before,
                    'unit': payload['currency'],
                    'formula': 'generation * conversion_to_kWh * tariff_value',
                    'input_refs': ['baseline_generation', 'scenario_generation', 'tariff_value'],
                    'interpretation': 'Gross electricity value at a fixed assumed realized price; not profit, GDP or social welfare.',
                    'excluded_effects': ['operating_costs', 'tax', 'curtailment', 'price_response', 'distributional_effects'],
                }
            else:
                outcomes['gross_energy_value'] = {'value': None, 'status': 'INSUFFICIENT_EVIDENCE'}
    if payload.get('recorded_workplaces') is not None:
        if require(('recorded_workplaces', 'workplace_semantics')):
            outcomes['recorded_workplaces'] = {
                'value': int(payload['recorded_workplaces']), 'unit': 'recorded_workplaces',
                'observed_at': payload.get('workforce_observed_at'),
                'input_refs': ['recorded_workplaces'],
                'interpretation': 'Recorded workplaces; not verified employee headcount or jobs created.',
            }
            if payload.get('workforce_observed_at') is None:
                gap('workforce_observed_at', 'Undated source snapshot; no annual or temporal employment claim supported.')
        else:
            outcomes['recorded_workplaces'] = {'value': None, 'status': 'INSUFFICIENT_EVIDENCE'}
    if payload.get('exposed_population') is not None:
        if require(('exposed_population', 'exposure_method')):
            outcomes['scenario_population'] = {
                'value': int(payload['exposed_population']), 'unit': 'people',
                'input_refs': ['exposed_population'],
                'interpretation': 'Population specified for a scenario; not verified affected people or beneficiaries.',
            }
        else:
            outcomes['scenario_population'] = {'value': None, 'status': 'INSUFFICIENT_EVIDENCE'}
    if not outcomes:
        gap('outcome_inputs', 'Supply energy, workplace or explicit scenario population inputs.')
    try:
        json.dumps(outcomes, allow_nan=False)
    except (ValueError, OverflowError):
        raise ValueError('Calculation overflow; results must be finite') from None
    supported = any(v.get('value') is not None or 'baseline' in v for v in outcomes.values())
    return {
        'model_version': MODEL_VERSION,
        'entity_id': payload.get('entity_id'),
        'status': ('PARTIAL' if gaps else 'SUPPORTED_SCENARIO') if supported else 'INSUFFICIENT_EVIDENCE',
        'causal_claim_allowed': False,
        'input_hash': hashlib.sha256(serialized.encode('utf-8')).hexdigest(),
        'input_snapshot': json.loads(serialized),
        'period': {'start': payload.get('period_start'), 'end': payload.get('period_end')},
        'outcomes': outcomes, 'gaps': gaps, 'provenance': provenance, 'assumptions': assumptions,
        'evidence_validation': 'CALLER_ATTRIBUTED_NOT_INDEPENDENTLY_VERIFIED',
        'limitations': ['Scenario arithmetic does not identify causal socioeconomic effects.',
                        'National or regional context does not establish plant-level attribution.'],
    }
