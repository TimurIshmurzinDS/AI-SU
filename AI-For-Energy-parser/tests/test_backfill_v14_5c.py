from src.backfill.full_pipeline import (
    FullBackfillResult,
    FullBackfillStage,
)


def test_v14_5c_stage_model():
    stage = FullBackfillStage(
        name="test",
        command=["python", "-V"],
    )

    assert stage.status == "PENDING"
    assert stage.return_code is None


def test_v14_5c_result_model():
    result = FullBackfillResult(
        source="kazhydromet",
        from_date="2020-01-01",
        to_date="2023-12-31",
        apply=False,
        dpi=300,
    )

    assert result.source == "kazhydromet"
    assert result.apply is False
    assert result.dpi == 300


def test_v14_5c_arbitrary_date_ranges():
    result = FullBackfillResult(
        source="kazhydromet",
        from_date="2017-06-15",
        to_date="2021-11-03",
        apply=False,
        dpi=300,
    )

    assert result.from_date == "2017-06-15"
    assert result.to_date == "2021-11-03"
