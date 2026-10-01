from __future__ import annotations

from types import SimpleNamespace

from backend.agent_hub.adaptive_evidence import DecisionState
from backend.agent_hub.ai_su_local import AiSuEvidenceSynthesizer


def _evidence() -> dict:
    return {
        "adaptive_evidence": {
            "evidence_items": [
                {
                    "evidence_id": "ev_1234567890abcdef",
                    "requirement_id": "r1",
                    "store": "dwh",
                    "evidence_type": "NUMERIC",
                    "epistemic_type": "OBSERVED",
                    "value": {"value": 42, "unit": "m3/s"},
                    "source_id": "kazhydromet",
                }
            ],
            "requirements": [],
            "coverage": {"decision": "PARTIAL"},
            "computations": [],
            "conflicts": [],
            "quality_profiles": [],
        },
        "validation": {},
    }


def test_backend_decision_overrides_local_model(monkeypatch):
    responses = iter([{
        "text": '{"decision":"SATISFIED","answer":"Расход равен 42 m3/s.","evidence_refs":["E1"],"unsupported_claims":[]}',
        "model": "AI-Su",
    }])

    def fake_post(*args, **kwargs):
        body = next(responses)
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: body)

    monkeypatch.setattr("backend.agent_hub.ai_su_local.httpx.post", fake_post)
    report, meta = AiSuEvidenceSynthesizer().synthesize(
        question="Каков расход?",
        evidence=_evidence(),
        authoritative_decision=DecisionState.PARTIAL,
    )

    assert "authoritative-decision:PARTIAL" in report
    assert meta["model_decision"] == "SATISFIED"
    assert meta["authoritative_decision"] == "INSUFFICIENT"
    assert meta["decision_overridden_by_backend"] is True
    assert meta["validated_evidence_refs"] == ["E1"]


def test_invalid_schema_gets_one_strict_retry(monkeypatch):
    responses = iter([
        {"text": "not json"},
        {"text": '{"decision":"INSUFFICIENT","answer":"Недостаточно данных.","evidence_refs":[],"unsupported_claims":["TEMPORAL_GAP"]}'},
    ])
    calls = []

    def fake_post(*args, **kwargs):
        calls.append(kwargs["json"])
        body = next(responses)
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: body)

    monkeypatch.setattr("backend.agent_hub.ai_su_local.httpx.post", fake_post)
    _, meta = AiSuEvidenceSynthesizer().synthesize(
        question="Есть ли данные?",
        evidence=_evidence(),
        authoritative_decision=DecisionState.PARTIAL,
    )

    assert len(calls) == 2
    assert "STRICT FORMAT RETRY" in calls[1]["messages"][-1]["content"]
    assert meta["schema_retry_used"] is True
