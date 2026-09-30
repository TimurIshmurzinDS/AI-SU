from __future__ import annotations

import unittest

from backend.agent_hub.decision_pipeline import DecisionSynthesizer
from backend.agent_hub.evidence_contract import (
    build_evidence_state,
    safe_evidence_response,
    validate_synthesis_draft,
)
from backend.agent_hub.prompts.claude_system import CLAUDE_SYSTEM_PROMPT


def statistical_evidence(
    *,
    paired: int = 0,
    pearson: float | None = None,
    coverage: bool = False,
    interpretation: str = "STATISTICAL_ASSOCIATION_NOT_CAUSAL",
) -> dict:
    return {
        "dwh": {
            "sql_results": [
                {
                    "name": "hydrology_generation_association",
                    "result": {
                        "rows": [
                            {
                                "paired_quarter_count": paired,
                                "pearson_correlation": pearson,
                                "meets_coverage_threshold": coverage,
                                "interpretation": interpretation,
                            }
                        ]
                    },
                }
            ]
        }
    }


class EvidenceContractUnitTests(unittest.TestCase):
    def test_safe_fallback_does_not_present_graph_triple_count_as_domain_metric(self) -> None:
        state = build_evidence_state(
            "Есть ли связь?",
            {"graph": {"neighborhoods": [{
                "subject": "HPP",
                "predicate": "https://aiforenergy.kz/ontology/locatedOn",
                "object": "River",
            }]}},
        )
        response = safe_evidence_response(state)
        self.assertIn("GraphDB triples", response)
        self.assertNotIn("(1)", response)

    def test_case_1_null_statistic_rejects_confirmation(self) -> None:
        state = build_evidence_state("Есть ли связь?", statistical_evidence())
        violations = validate_synthesis_draft(
            "Установлена прямая и статистически подтверждённая связь.", state
        )
        self.assertIn("STATISTICAL_ASSOCIATION_UNSUPPORTED", {item.code for item in violations})

    def test_single_pair_does_not_establish_statistical_association(self) -> None:
        state = build_evidence_state(
            "Есть ли связь?",
            statistical_evidence(paired=1, pearson=0.8, coverage=True),
        )
        self.assertFalse(state.statistical_analysis_available)

    def test_case_2_not_causal_rejects_causal_conclusion(self) -> None:
        state = build_evidence_state("Что влияет?", statistical_evidence(paired=8, pearson=0.7, coverage=True))
        violations = validate_synthesis_draft("Расход воды влияет на генерацию.", state)
        self.assertIn("CAUSAL_CLAIM_UNSUPPORTED", {item.code for item in violations})

    def test_case_3_schema_predicate_is_not_an_instance(self) -> None:
        state = build_evidence_state(
            "Какое водохранилище?",
            {"graph": {"schema": {"predicates": ["https://aiforenergy.kz/ontology/usesReservoir"]}}},
        )
        self.assertIn("usesreservoir", state.ontology_predicates)
        self.assertNotIn("usesreservoir", state.confirmed_relation_predicates)
        violations = validate_synthesis_draft(
            "Кербулакская ГЭС использует водохранилище Капшагай.", state
        )
        self.assertIn("INSTANTIATED_RELATION_UNSUPPORTED", {item.code for item in violations})

    def test_case_4_failed_coverage_must_remain_explicit(self) -> None:
        state = build_evidence_state("Есть ли связь?", statistical_evidence())
        codes = {item.code for item in validate_synthesis_draft("Связь не подтверждена.", state)}
        self.assertIn("COVERAGE_LIMITATION_OMITTED", codes)
        valid = validate_synthesis_draft(
            "Связь не подтверждена. Покрытие данных недостаточно, порог не достигнут. Причинность не установлена.",
            state,
        )
        self.assertEqual([], valid)

    def test_case_5_complete_evidence_passes_without_abstention(self) -> None:
        evidence = statistical_evidence(paired=12, pearson=0.62, coverage=True, interpretation="ASSOCIATION")
        evidence["graph"] = {
            "neighborhoods": [
                {
                    "subject": "Kerbulak HPP",
                    "predicate": "https://aiforenergy.kz/ontology/locatedOn",
                    "object": "Ile River",
                }
            ]
        }
        state = build_evidence_state("Есть ли связь?", evidence)
        self.assertTrue(state.statistical_analysis_available)
        self.assertEqual(
            [],
            validate_synthesis_draft(
                "Кербулакская ГЭС расположена на реке Или. Детерминированный расчёт поддерживает статистическую ассоциацию; причинность не установлена.",
                state,
            ),
        )

    def test_case_6_conflicting_evidence_allows_explicit_conflicting_result(self) -> None:
        state = build_evidence_state(
            "Что известно?",
            {"adaptive_evidence": {"conflicts": [{"left": "E1", "right": "E2"}]}},
        )
        self.assertTrue(state.conflicting_evidence)
        self.assertEqual(
            [],
            validate_synthesis_draft(
                "CONFLICTING: источники противоречат друг другу; причинность не установлена.", state
            ),
        )


class FakeAnthropicRuntime:
    provider = "anthropic"

    def __init__(self, responses: list[tuple[str, dict]]) -> None:
        self.responses = list(responses)
        self.calls: list[dict] = []
        self.continuation_calls: list[dict] = []

    def invoke(self, **kwargs):
        self.calls.append(kwargs)
        return self.responses.pop(0)

    def continue_text(self, **kwargs):
        self.continuation_calls.append(kwargs)
        return "Продолжение без новых утверждений.", {"stop_reason": "end_turn"}


class FakeNonClaudeRuntime(FakeAnthropicRuntime):
    provider = "openai"


class BadRequestError(Exception):
    pass


class RejectingAnthropicRuntime(FakeAnthropicRuntime):
    def __init__(self) -> None:
        super().__init__([])

    def invoke(self, **kwargs):
        self.calls.append(kwargs)
        raise BadRequestError("request rejected")


class ClaudeSynthesisIntegrationTests(unittest.TestCase):
    def test_anthropic_bad_request_returns_safe_report_not_pipeline_failure(self) -> None:
        runtime = RejectingAnthropicRuntime()
        text, meta = DecisionSynthesizer(runtime).synthesize(
            question="Есть ли связь?", evidence=statistical_evidence()
        )
        self.assertIn("INSUFFICIENT/PARTIAL", text)
        self.assertEqual(
            "provider_bad_request_safe_fallback",
            meta["evidence_contract"]["status"],
        )

    def test_non_claude_synthesis_contract_is_unchanged(self) -> None:
        runtime = FakeNonClaudeRuntime(
            [("Обычный ответ.", {"stop_reason": "end_turn"})]
        )
        _, meta = DecisionSynthesizer(runtime).synthesize(question="Вопрос", evidence={})
        self.assertNotIn(CLAUDE_SYSTEM_PROMPT, runtime.calls[0]["system"])
        self.assertNotIn("EVIDENCE_STATE", runtime.calls[0]["user"])
        self.assertNotIn("evidence_contract", meta)

    def test_all_anthropic_synthesis_passes_use_central_system(self) -> None:
        runtime = FakeAnthropicRuntime(
            [
                ("Статистически подтверждённая связь. Причинность не установлена.", {"stop_reason": "end_turn"}),
                (
                    "Статистическая зависимость не подтверждена. Покрытие данных недостаточно. Причинность не установлена.",
                    {"stop_reason": "end_turn"},
                ),
            ]
        )
        text, meta = DecisionSynthesizer(runtime).synthesize(
            question="Есть ли связь?", evidence=statistical_evidence()
        )
        self.assertEqual(2, len(runtime.calls))
        self.assertTrue(all(CLAUDE_SYSTEM_PROMPT in call["system"] for call in runtime.calls))
        self.assertIn("EVIDENCE_STATE", runtime.calls[0]["user"])
        self.assertIn("Your previous draft violated the evidence contract.", runtime.calls[1]["user"])
        self.assertEqual("regenerated", meta["evidence_contract"]["status"])
        self.assertIn("не подтверждена", text)

    def test_second_violation_returns_safe_fallback_after_one_retry(self) -> None:
        bad = "Выявлена корреляция, которая влияет на генерацию."
        runtime = FakeAnthropicRuntime(
            [(bad, {"stop_reason": "end_turn"}), (bad, {"stop_reason": "end_turn"})]
        )
        text, meta = DecisionSynthesizer(runtime).synthesize(
            question="Есть ли связь?", evidence=statistical_evidence()
        )
        self.assertEqual(2, len(runtime.calls))
        self.assertEqual("safe_fallback", meta["evidence_contract"]["status"])
        self.assertIn("INSUFFICIENT/PARTIAL", text)
        self.assertNotIn("Выявлена корреляция", text)

    def test_continuation_uses_same_central_system(self) -> None:
        runtime = FakeAnthropicRuntime(
            [("Наблюдения представлены.", {"stop_reason": "max_tokens"})]
        )
        DecisionSynthesizer(runtime).synthesize(question="Что известно?", evidence={})
        self.assertEqual(1, len(runtime.continuation_calls))
        self.assertIn(CLAUDE_SYSTEM_PROMPT, runtime.continuation_calls[0]["system"])

    def test_bad_query_regression_is_corrected_by_contract(self) -> None:
        before = "Установлена прямая и статистически подтверждённая связь."
        after = (
            "Топологическая связь подтверждается для части объектов. Гидрологические наблюдения присутствуют. "
            "Статистическая зависимость с генерацией не подтверждена. Количественную силу связи определить нельзя. "
            "Причинность не установлена. Покрытие данных недостаточно, порог не достигнут."
        )
        runtime = FakeAnthropicRuntime(
            [(before, {"stop_reason": "end_turn"}), (after, {"stop_reason": "end_turn"})]
        )
        text, meta = DecisionSynthesizer(runtime).synthesize(
            question="Связаны ли гидрологические показатели и генерация ГЭС?",
            evidence=statistical_evidence(),
        )
        self.assertEqual("regenerated", meta["evidence_contract"]["status"])
        self.assertIn("не подтверждена", text)
        self.assertIn("силу связи определить нельзя", text)
        self.assertIn("Причинность не установлена", text)


if __name__ == "__main__":
    unittest.main()
