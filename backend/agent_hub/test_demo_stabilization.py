from backend.agent_hub import decision
from backend.agent_hub import decision_pipeline as pipeline


def test_authentication_failure_is_persisted_as_controlled_report(monkeypatch):
    class AuthenticationError(Exception):
        pass

    class BrokenPipeline:
        runtime = type("Runtime", (), {"provider": "anthropic", "model": "test-model"})()

        def __init__(self, runtime=None):
            pass

        def run(self, question):
            raise AuthenticationError("secret provider response must not leak")

    saved = []

    def fake_insert_report(**kwargs):
        saved.append(kwargs)
        return {"id": 42, **kwargs}

    monkeypatch.setattr(decision, "DecisionPipeline", BrokenPipeline)
    monkeypatch.setattr(decision, "insert_report", fake_insert_report)
    report = decision.create_decision_report(question="general query", user_id=1, thread_id=8)
    assert report["id"] == 42
    assert report["content_json"]["decision_state"] == "LLM_AUTHENTICATION_FAILED"
    assert "Ошибка авторизации LLM-провайдера" in report["content_markdown"]
    assert "источников данных" not in report["content_markdown"]
    assert "secret provider response" not in report["content_markdown"]
    assert saved[0]["status"] == "failed"


def test_water_2026_query_keeps_scoped_evidence_without_llm(monkeypatch):
    def fake_sql(sql, *, limit):
        assert "vw_hydropost_observations" in sql
        return {"rows": [{"parameter_name": "discharge", "unit": "m3/s",
                          "record_count": 8, "entity_count": 2,
                          "first_date": "2026-03-01", "last_date": "2026-09-07"}]}

    monkeypatch.setattr(pipeline, "run_readonly_sql", fake_sql)
    result = pipeline._water_2026_summary("Сделай анализ водных ресурсов на 2026 год")
    assert result["decision_state"] == "PARTIAL"
    assert result["metadata"]["llm_usage"] == "none_deterministic_path"
    assert result["evidence"]["dwh"]["sql_results"][0]["result"]["rows"][0]["record_count"] == 8
    assert "2026-09-07" in result["report"]
