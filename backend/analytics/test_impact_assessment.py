import math

import pytest

from backend.analytics.impact_assessment import assess_impacts


def scenario():
    return {
        'entity_id': 'test-hpp',
        'baseline_generation': 1,
        'scenario_generation': 2,
        'generation_unit': 'MWh',
        'period_start': '2025-01-01',
        'period_end': '2025-03-31',
        'tariff_value': 10,
        'tariff_unit': 'KZT/kWh',
        'currency': 'KZT',
        'tariff_period_start': '2025-01-01',
        'tariff_period_end': '2025-03-31',
        'evidence': {
            'baseline_generation': {'source_id': 'meter', 'source_locator': 'row-1'},
            'scenario_generation': {'assumption': 'Explicit illustrative doubling'},
            'tariff_value': {'assumption': 'Illustrative fixed selling price'},
        },
    }


def test_gross_energy_value_and_differences_preserve_assumptions():
    result = assess_impacts(scenario())
    assert result['status'] == 'SUPPORTED_SCENARIO'
    assert result['outcomes']['generation_change']['value'] == 1
    assert result['outcomes']['gross_energy_value']['baseline'] == 10000
    assert result['outcomes']['gross_energy_value']['scenario'] == 20000
    assert result['outcomes']['gross_energy_value']['change'] == 10000
    assert result['outcomes']['gross_energy_value']['unit'] == 'KZT'
    assert result['causal_claim_allowed'] is False
    assert result['assumptions']
    assert result['input_hash'] == assess_impacts(dict(reversed(list(scenario().items()))))['input_hash']


def test_missing_units_and_evidence_are_gaps_not_zero_or_market_defaults():
    payload = scenario()
    payload['generation_unit'] = None
    payload['tariff_unit'] = None
    payload['evidence'] = {}
    result = assess_impacts(payload)
    assert result['status'] == 'INSUFFICIENT_EVIDENCE'
    assert result['outcomes']['gross_energy_value']['value'] is None
    assert {'generation_unit', 'tariff_unit', 'baseline_generation.evidence'} <= {g['field'] for g in result['gaps']}


@pytest.mark.parametrize('field,value', [
    ('baseline_generation', -1), ('scenario_generation', math.inf),
    ('tariff_value', math.nan), ('recorded_workplaces', True),
    ('recorded_workplaces', 1.5), ('exposed_population', -2),
    ('generation_unit', 'SOURCE_REFERENCE_SCALE_UNSPECIFIED'),
    ('tariff_unit', 'RUB/kWh'), ('currency', 'KZT/thousand'),
    ('baseline_generation', '1'), ('evidence', []),
    ('period_start', '2025-02-30'),
])
def test_invalid_inputs_raise_value_error(field, value):
    payload = scenario()
    payload[field] = value
    with pytest.raises(ValueError):
        assess_impacts(payload)


def test_currency_mismatch_and_period_mismatch_are_rejected():
    for extra in [
        {'currency': 'USD'},
        {'baseline_period_start': '2024-01-01', 'baseline_period_end': '2024-03-31'},
        {'period_end': '2024-01-01'},
    ]:
        with pytest.raises(ValueError):
            assess_impacts({**scenario(), **extra})


def test_no_evidence_and_unknown_workplace_semantics_block_social_claims():
    result = assess_impacts({'recorded_workplaces': 329})
    assert result['outcomes']['recorded_workplaces']['value'] is None
    assert result['causal_claim_allowed'] is False


def test_workplaces_are_descriptive_and_undated_not_created_jobs():
    result = assess_impacts({
        'recorded_workplaces': 329,
        'workplace_semantics': 'SOURCE_WORKPLACES_NOT_VERIFIED_EMPLOYEE_HEADCOUNT',
        'evidence': {'recorded_workplaces': {'source_id': 'registry', 'source_locator': 'rows-1-19'}},
    })
    outcome = result['outcomes']['recorded_workplaces']
    assert outcome['value'] == 329
    assert outcome['observed_at'] is None
    assert outcome['interpretation'] == 'Recorded workplaces; not verified employee headcount or jobs created.'
    assert 'workforce_observed_at' in {g['field'] for g in result['gaps']}


def test_population_requires_explicit_exposure_scenario_not_same_river():
    payload = {'exposed_population': 10, 'evidence': {'exposed_population': {'assumption': 'Scenario count'}}}
    assert assess_impacts(payload)['outcomes']['scenario_population']['value'] is None
    payload['exposure_method'] = 'USER_DEFINED_SCENARIO'
    assert assess_impacts(payload)['outcomes']['scenario_population']['value'] == 10


def test_zero_baseline_never_creates_percent_or_infinite_output():
    payload = scenario()
    payload['baseline_generation'] = 0
    result = assess_impacts(payload)
    assert result['outcomes']['generation_change']['percent'] is None
    assert result['outcomes']['gross_energy_value']['baseline'] == 0


def test_overflow_and_unrecognized_payload_are_rejected():
    with pytest.raises(ValueError):
        assess_impacts({**scenario(), 'scenario_generation': 1e308})
    with pytest.raises(ValueError):
        assess_impacts([])


def test_evidence_requires_locator_and_inputs_change_hash():
    payload = scenario()
    payload['evidence']['baseline_generation'] = {'source_id': 'untraceable'}
    assert assess_impacts(payload)['outcomes']['generation_change']['value'] is None
    changed = {**scenario(), 'scenario_generation': 3}
    assert assess_impacts(changed)['input_hash'] != assess_impacts(scenario())['input_hash']


@pytest.mark.parametrize('extra', [{'discount_rate': 0.1}, {'entity_id': {}}, {'entity_id': ''}])
def test_unsupported_fields_and_invalid_entity_metadata_are_rejected(extra):
    with pytest.raises(ValueError):
        assess_impacts({**scenario(), **extra})


def test_result_snapshot_does_not_mutate_with_callers_dictionary():
    payload = scenario()
    result = assess_impacts(payload)
    payload['baseline_generation'] = 999
    payload['evidence']['baseline_generation']['source_id'] = 'changed'
    assert result['input_snapshot']['baseline_generation'] == 1
    assert result['input_snapshot']['evidence']['baseline_generation']['source_id'] == 'meter'


@pytest.mark.parametrize('evidence', [
    {'unsupported': {'assumption': 'ignored field'}},
    {'baseline_generation': {'source_id': 'x', 'source_locator': 'y', 'verified': True}},
])
def test_unknown_evidence_fields_rejected(evidence):
    with pytest.raises(ValueError):
        assess_impacts({**scenario(), 'evidence': evidence})


def test_tariff_period_mismatch_rejected_even_with_assumption():
    with pytest.raises(ValueError):
        assess_impacts({**scenario(), 'tariff_period_start': '2024-01-01', 'tariff_period_assumption': 'use anyway'})


def test_tariff_period_required_or_explicit_assumption():
    payload = scenario()
    del payload['tariff_period_start']
    del payload['tariff_period_end']
    result = assess_impacts(payload)
    assert result['outcomes']['gross_energy_value']['value'] is None
    payload['tariff_period_assumption'] = 'Assume this fixed price applies throughout the shared period.'
    result = assess_impacts(payload)
    assert result['outcomes']['gross_energy_value']['change'] == 10000
    assert any(a['field'] == 'tariff_period_assumption' for a in result['assumptions'])
