from src.web_semantics.adapters.iha import (
    IHAOutlook2025SemanticAdapter,
)


def test_iha_semantic_adapter_extracts_global_metrics():
    text = """
    Global hydropower capacity grew by 24.6GW in 2024,
    including 16.2GW of conventional hydropower and
    8.4GW of pumped storage hydropower.

    The global hydropower development pipeline now exceeds
    1,075GW, including 600GW of pumped storage and
    475GW of conventional projects.

    Europe saw a decade-high 680TWh in hydropower generation.
    """

    result = (
        IHAOutlook2025SemanticAdapter()
        .extract(
            source_name="iha-outlook-2025",
            url="https://www.hydropower.org/test",
            title="IHA",
            text=text,
        )
    )

    facts = {
        item.parameter:
        item
        for item
        in result.facts
    }

    assert (
        facts[
            "capacity_added_total"
        ].value
        == 24.6
    )

    assert (
        facts[
            "development_pipeline_total"
        ].value
        == 1075.0
    )

    assert (
        facts[
            "hydropower_generation"
        ].value
        == 680.0
    )
