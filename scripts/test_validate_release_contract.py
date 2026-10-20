from scripts.validate_release import NATIONAL_BASIN_IDS, operational_contract_failures


def test_operational_release_contract_is_complete():
    assert len(NATIONAL_BASIN_IDS) == 8
    assert operational_contract_failures() == []
