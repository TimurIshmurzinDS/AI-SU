from backend.agent_hub.evidence_validator import EvidenceValidator


def test_tariff_is_registry_question():
    assert EvidenceValidator._is_registry_question(
        "Как тариф связан с выработкой?",
        {
            "domain": [],
            "metrics": [],
            "analysis_tasks": [],
        },
    )


def test_workforce_is_registry_question():
    assert EvidenceValidator._is_registry_question(
        "Как рабочие места связаны с генерацией?",
        {
            "domain": [],
            "metrics": [],
            "analysis_tasks": [],
        },
    )


def test_ecology_detection():
    assert EvidenceValidator._is_ecology_question(
        "Как гидроэнергия связана с экологией?",
        {
            "domain": [],
            "metrics": [],
            "analysis_tasks": [],
        },
    )
