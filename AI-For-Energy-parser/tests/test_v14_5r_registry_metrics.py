from src.importers.kz_hydro_registry import extract_tariff_metric, extract_workforce_metrics
from src.graph import vocab


def test_workforce_total_is_derived():
    x = extract_workforce_metrics({"Женские рабочие места": 3, "Мужские рабочие места": 19})
    assert x["female_jobs"] == 3
    assert x["male_jobs"] == 19
    assert x["total_jobs"] == 22
    assert x["total_jobs_derivation"] == "DERIVED_SUM_OF_GENDER_COUNTS"


def test_blank_workforce_is_not_forward_filled():
    x = extract_workforce_metrics({"Женские рабочие места": None, "Мужские рабочие места": None})
    assert x["female_jobs"] is None
    assert x["male_jobs"] is None
    assert x["total_jobs"] is None
    assert x["source_has_workforce"] is False


def test_partial_workforce_has_no_fake_total():
    x = extract_workforce_metrics({"Женские рабочие места": 5, "Мужские рабочие места": None})
    assert x["female_jobs"] == 5
    assert x["male_jobs"] is None
    assert x["total_jobs"] is None


def test_zero_is_real_workforce_value():
    x = extract_workforce_metrics({"Женские рабочие места": 0, "Мужские рабочие места": 0})
    assert x["total_jobs"] == 0
    assert x["source_has_workforce"] is True


def test_non_integer_is_raw_and_flagged():
    x = extract_workforce_metrics({"Женские рабочие места": 3.5, "Мужские рабочие места": 10})
    assert x["female_jobs"] is None
    assert x["female_jobs_raw"] == "3.5"
    assert x["total_jobs"] is None
    assert any(v.startswith("WORKFORCE_NON_INTEGER") for v in x["quality_flags"])


def test_tariff_unit_is_not_invented():
    x = extract_tariff_metric({"Тариф": 13.0})
    assert x["tariff_value"] == 13.0
    assert x["tariff_unit"] is None
    assert x["unit_status"] == "UNSPECIFIED_IN_SOURCE"


def test_graph_vocab_has_workforce_properties():
    assert vocab.EMPLOYEE_COUNT.endswith("employeeCount")
    assert vocab.FEMALE_EMPLOYEE_COUNT.endswith("femaleEmployeeCount")
    assert vocab.MALE_EMPLOYEE_COUNT.endswith("maleEmployeeCount")
