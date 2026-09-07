from src.dwh.value_codec import (
    split_value,
)


def test_numeric_value_goes_to_numeric_column():
    numeric, text, payload = (
        split_value(
            1.79
        )
    )

    assert numeric == 1.79
    assert text is None
    assert payload is None


def test_text_value_goes_to_text_column():
    numeric, text, payload = (
        split_value(
            "ice"
        )
    )

    assert numeric is None
    assert text == "ice"
    assert payload is None


def test_object_value_goes_to_json_column():
    numeric, text, payload = (
        split_value(
            {
                "x": 1
            }
        )
    )

    assert numeric is None
    assert text is None
    assert '"x": 1' in payload
