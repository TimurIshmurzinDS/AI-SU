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
