from src.web_refresh.incremental_projection import PROJECTABLE_EVENTS


def test_only_new_and_changed_are_projectable():
    assert PROJECTABLE_EVENTS == {"NEW", "CHANGED"}
    assert "UNCHANGED" not in PROJECTABLE_EVENTS
    assert "MISSING" not in PROJECTABLE_EVENTS
