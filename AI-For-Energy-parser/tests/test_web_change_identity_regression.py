from src.web_refresh.identity import (
    fact_identity_key,
    fact_value_signature,
)


def test_changed_value_keeps_identity_but_changes_signature():
    base = {
        "global_entity_id": "e1",
        "parameter": "installed_generation_capacity",
        "observed_date": "2026-01-01",
        "period_year": None,
        "value": 26807.0,
        "value_text": None,
        "unit": "MW",
        "comparator": None,
        "metadata": {},
    }

    changed = {
        **base,
        "value": 27000.0,
    }

    assert fact_identity_key(base) == fact_identity_key(changed)
    assert fact_value_signature(base) != fact_value_signature(changed)
