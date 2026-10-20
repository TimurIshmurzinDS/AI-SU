from pathlib import Path

from scripts.evaluate_water_analyst import evaluate_benchmark, load_cases


ROOT = Path(__file__).resolve().parents[2]
BENCHMARK = ROOT / "research" / "benchmarks" / "water_analyst_v1.jsonl"


def test_water_analyst_benchmark_covers_all_basins_and_passes_release_gates():
    cases = load_cases(BENCHMARK)
    assert {case["basin_id"] for case in cases} == {
        "ARAL_SYRDARYA", "BALKHASH_ALAKOL", "IRTYSH", "ISHIM",
        "NURA_SARYSU", "TOBOL_TORGAI", "ZHAYIK_CASPIAN", "SHU_TALAS",
    }
    result = evaluate_benchmark(cases)
    assert result["status"] == "PASS", result
    assert result["metrics"]["evidence_coverage"] >= 0.95
    assert result["metrics"]["numerical_faithfulness"] == 1.0
    assert result["metrics"]["blocker_correctness"] == 1.0
    assert result["metrics"]["observation_forecast_distinction"] == 1.0
    assert result["metrics"]["topology_path_accuracy"] == 1.0


def test_benchmark_has_unsupported_flood_certainty_case():
    cases = load_cases(BENCHMARK)
    flood = next(case for case in cases if case["case_id"] == "shu-talas-flood-certainty")
    assert flood["expected"]["decision"] == "ABSTAIN"
    assert "EXPERIMENTAL_FLOOD_WARNING_MISSING" in flood["expected"]["required_blockers"]
