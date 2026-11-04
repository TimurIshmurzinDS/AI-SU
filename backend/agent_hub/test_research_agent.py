from types import SimpleNamespace

import pytest

from backend.agent_hub import research_agent
from backend.agent_hub import decision
from backend.agent_hub.providers import AnthropicDecisionProvider, _bounded_tool_result


class FakeProvider:
    def __init__(self, *, model=None, api_key=None):
        assert model == "claude-test"
        assert api_key == "secret-test"

    def generate(self, *, question, system_prompt, tool_runner):
        assert question == "Какие есть ГЭС?"
        assert "# Ответ" in system_prompt
        tool_runner("get_data_catalog", {"search": "hydropower", "include_counts": True})
        tool_runner("run_readonly_sql", {"sql": "SELECT 1 AS value", "limit": 10})
        return "# Ответ\n\nНайдена одна проверочная строка.\n\n# Технические детали\n\nDWH.", {
            "model": "claude-test",
            "tool_trace": [{"tool": "run_readonly_sql"}],
        }


def test_claude_research_keeps_tool_evidence_and_answers(monkeypatch):
    monkeypatch.setattr(
        research_agent,
        "data_catalog",
        lambda **_kwargs: {"dataset_count": 2, "datasets": []},
    )
    monkeypatch.setattr(
        research_agent,
        "run_readonly_sql",
        lambda *_args, **_kwargs: {"row_count": 1, "rows": [{"value": 1}]},
    )

    result = research_agent.run_claude_research(
        "Какие есть ГЭС?",
        user_id=7,
        runtime=SimpleNamespace(model="claude-test", api_key="secret-test"),
        provider_factory=FakeProvider,
    )

    assert result["decision_state"] == "ANSWER"
    assert result["metadata"]["architecture"] == "bounded_llm_tool_loop"
    assert result["metadata"]["tool_call_count"] == 2
    assert [item["evidence_id"] for item in result["evidence"]["agentic_tools"]] == [
        "T1", "T2"
    ]


def test_recent_reports_are_tenant_scoped(monkeypatch):
    observed = {}

    def fake_list_reports(*, user_id, limit):
        observed.update(user_id=user_id, limit=limit)
        return [{"id": 1, "title": "Own report", "content_markdown": "secret body"}]

    monkeypatch.setattr(research_agent, "list_reports", fake_list_reports)
    result = research_agent._execute_tool(
        "get_recent_reports", {"limit": 50}, user_id=19
    )

    assert observed == {"user_id": 19, "limit": 10}
    assert result["reports"] == [
        {
            "id": 1,
            "report_type": None,
            "title": "Own report",
            "summary": None,
            "generated_at": None,
            "status": None,
        }
    ]


def test_unknown_research_tool_is_rejected():
    with pytest.raises(ValueError, match="Unsupported research tool"):
        research_agent._execute_tool("mutate_database", {}, user_id=1)


def test_prepared_surface_area_analysis_reaches_synthesis():
    analysis = {"kind": "surface_area_analysis", "entity_id": "ent_balkhash", "state": "PARTIAL",
                "series": [], "warnings": ["TEMPORAL_COVERAGE_INCOMPLETE"]}

    class AreaProvider:
        def __init__(self, **kwargs):
            pass

        def generate(self, *, question, system_prompt, tool_runner):
            assert "ent_balkhash" in system_prompt
            assert "TEMPORAL_COVERAGE_INCOMPLETE" in system_prompt
            return "# Ответ\n\nНедостаточно данных за три года.", {}

    result = research_agent.run_claude_research("площадь Балхаша за 3 года", user_id=7,
        runtime=SimpleNamespace(), provider_factory=AreaProvider, surface_area_analyses=[analysis])
    assert result["decision_state"] == "PARTIAL"
    assert result["evidence"]["surface_area_analyses"][0]["state"] == "PARTIAL"


def test_local_area_report_persists_interactive_attachment_without_invented_model_numbers(monkeypatch):
    analysis = {"kind": "surface_area_analysis", "entity_id": "ent_balkhash", "label": "Балхаш",
                "state": "NO_DATA", "start": "2023-10-21", "end": "2026-10-21", "series": [], "warnings": []}
    monkeypatch.setattr(decision, "prepare_surface_area_attachments", lambda *args: [analysis])

    class Pipeline:
        def __init__(self, **kwargs):
            self.runtime = SimpleNamespace(model="aisu-local", provider="ai_su_local")

        def run(self, *args):
            raise AssertionError("An empty area series must not produce model-generated measurements")

    monkeypatch.setattr(decision, "DecisionPipeline", Pipeline)
    monkeypatch.setattr(decision, "insert_report", lambda **kwargs: kwargs)
    report = decision.create_decision_report(question="площадь Балхаша за 3 года", user_id=1, synthesis_provider="ai_su_local")
    assert report["content_json"]["attachments"] == [analysis]
    assert report["content_json"]["decision_state"] == "PARTIAL"
    assert "2023-10-21" in report["content_markdown"]
    assert report["provider"] == "dwh"


def test_tool_result_serialization_is_bounded_and_valid_json():
    import json

    rendered = _bounded_tool_result(
        {"row_count": 500, "rows": [{"value": "x" * 200} for _ in range(500)]},
        max_chars=2000,
    )
    payload = json.loads(rendered)

    assert len(rendered) <= 2000
    assert payload["rows_truncated"] is True
    assert payload["rows_total"] == 500
    assert 0 < len(payload["rows"]) < 500


def test_anthropic_provider_executes_bounded_tool_loop_without_network():
    responses = [
        SimpleNamespace(
            content=[{
                "type": "tool_use",
                "id": "call-1",
                "name": "run_readonly_sql",
                "input": {"sql": "SELECT 1 AS value", "limit": 10},
            }],
            stop_reason="tool_use",
            usage=None,
        ),
        SimpleNamespace(
            content=[{"type": "text", "text": "# Ответ\n\nФакт."}],
            stop_reason="end_turn",
            usage=None,
        ),
    ]

    class Messages:
        def create(self, **_kwargs):
            return responses.pop(0)

    provider = object.__new__(AnthropicDecisionProvider)
    provider.model = "claude-test"
    provider.sdk_version = "test"
    provider.client = SimpleNamespace(messages=Messages())
    calls = []

    text, metadata = provider.generate(
        question="question",
        system_prompt="system",
        tool_runner=lambda name, inputs: calls.append((name, inputs)) or {
            "row_count": 1,
            "rows": [{"value": 1}],
        },
    )

    assert text.startswith("# Ответ")
    assert calls == [("run_readonly_sql", {"sql": "SELECT 1 AS value", "limit": 10})]
    assert metadata["stop_reason"] == "end_turn"
    assert metadata["tool_trace"][0]["is_error"] is False


def test_decision_report_uses_research_loop_by_default(monkeypatch):
    runtime = SimpleNamespace(provider="anthropic", model="claude-test", api_key="secret")
    expected_runtime = runtime

    class FakePipeline:
        def __init__(self, runtime=None, **_kwargs):
            self.runtime = runtime or expected_runtime

        def run(self, _question):
            raise AssertionError("legacy pipeline must not run in research mode")

    result = {
        "report": "# Ответ\n\nФакт.\n\n# Технические детали\n\nDWH.",
        "decision_state": "ANSWER",
        "demand": {"intent": "LLM_RESEARCH_AGENT"},
        "evidence": {"agentic_tools": []},
        "metadata": {
            "architecture": "bounded_llm_tool_loop",
            "tool_call_count": 1,
            "synthesis": {"provider_effective": "anthropic", "model": "claude-test"},
        },
    }
    monkeypatch.delenv("DECISION_AGENT_MODE", raising=False)
    monkeypatch.setattr(decision, "DecisionPipeline", FakePipeline)
    monkeypatch.setattr(decision, "run_claude_research", lambda *args, **kwargs: result)
    monkeypatch.setattr(decision, "insert_report", lambda **kwargs: kwargs)

    saved = decision.create_decision_report(
        question="Какие есть ГЭС?", user_id=7, thread_id=3, runtime=runtime
    )

    assert saved["content_json"]["architecture"] == "bounded_llm_tool_loop"
    assert saved["metrics"]["retrieval_step_count"] == 1
    assert saved["provider"] == "anthropic"
