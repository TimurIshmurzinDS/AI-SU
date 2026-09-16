from backend.agent_hub.evidence_validator import EvidenceValidator


def test_generation_question_detection_ru():
    assert EvidenceValidator._is_generation_question(
        "Как росла выработка ГЭС?",
        {
            "domain": ["hydropower"],
            "metrics": ["generation"],
            "analysis_tasks": ["trend"],
        },
    )


def test_generation_question_detection_en():
    assert EvidenceValidator._is_generation_question(
        "Hydropower generation trend",
        {
            "domain": [],
            "metrics": [],
            "analysis_tasks": [],
        },
    )


def test_non_generation_question():
    assert not EvidenceValidator._is_generation_question(
        "Сколько гидропостов в базе?",
        {
            "domain": ["hydrology"],
            "metrics": ["station_count"],
            "analysis_tasks": [],
        },
    )


def test_hydropower_relationship_is_not_misclassified_as_generation():
    assert not EvidenceValidator._is_generation_question(
        "Какие гидропосты связаны с рекой Шарын и рекой Или?",
        {
            "domain": ["hydrology", "hydropower"],
            "metrics": [],
            "analysis_tasks": ["relationship_analysis"],
        },
    )


def test_malformed_optional_demand_fields_do_not_break_detection():
    assert not EvidenceValidator._is_generation_question(
        "River station topology",
        {
            "domain": None,
            "metrics": None,
            "analysis_tasks": None,
        },
    )


def test_validation_enrichment_failure_degrades_instead_of_raising(monkeypatch):
    validator = EvidenceValidator()
    monkeypatch.setattr(
        validator,
        "_validate_generation",
        lambda validation: (_ for _ in ()).throw(ValueError("blocked view")),
    )

    result = validator.validate(
        question="Hydropower generation trend",
        demand={"domain": [], "metrics": [], "analysis_tasks": []},
        evidence={},
    )

    assert result["status"] == "degraded"
    assert result["warnings"][0]["code"] == "GENERATION_VALIDATION_UNAVAILABLE"
