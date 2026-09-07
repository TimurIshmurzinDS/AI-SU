from src.web_refresh.change_verifier import ChangedFlowVerifier


def test_changed_flow_is_versioned_and_projectable():
    result = ChangedFlowVerifier().run()

    assert result.passed
    assert result.first_event == "NEW"
    assert result.second_event == "CHANGED"
    assert result.same_identity is True
    assert result.old_status == "SUPERSEDED"
    assert result.new_status == "CURRENT"
    assert result.new_version == 2
    assert result.supersedes == "verification-fact-v1"
    assert result.projectable is True
