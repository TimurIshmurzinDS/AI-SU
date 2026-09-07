from src.web_refresh.semantic_fingerprint import semantic_fingerprint


def make_fact(value):
    return {
        "global_entity_id": "e1",
        "parameter": "capacity",
        "observed_date": "2026-01-01",
        "period_year": None,
        "value": value,
        "value_text": None,
        "unit": "MW",
        "comparator": None,
        "source_name": "kegoc",
        "metadata": {},
    }


def test_semantic_fingerprint_ignores_order():
    first = [
        make_fact(10),
        {
            **make_fact(20),
            "parameter": "available_capacity",
        },
    ]
    second = list(reversed(first))

    assert semantic_fingerprint(first) == semantic_fingerprint(second)


def test_semantic_fingerprint_changes_when_value_changes():
    assert semantic_fingerprint([make_fact(10)]) != semantic_fingerprint([make_fact(11)])
