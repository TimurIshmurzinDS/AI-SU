from src.orchestration.all_sources import build_plan, run_all_sources


def test_build_plan_apply_contains_all_current_source_paths():
    stages = build_plan(
        from_date="2025-01-01",
        to_date="2026-08-25",
        apply=True,
        max_historical_items=3,
    )
    names = [s.name for s in stages]
    assert "web-current-all" in names
    assert "web-entities-kegoc" in names
    assert "web-entities-gem-hydropower" in names
    assert "web-entities-iha-outlook-2025" in names
    assert "gem-wiki-datalake" in names
    assert "kazhydromet-historical" in names
    assert "graph-build-global" in names
    assert "graph-load-global" in names
    assert "production-check" in names


def test_historical_limit_is_forwarded_only_to_kazhydromet():
    stages = build_plan(
        from_date="2025-01-01",
        to_date="2026-08-25",
        apply=True,
        max_historical_items=7,
    )
    hist = next(s for s in stages if s.name == "kazhydromet-historical")
    assert "--max-items" in hist.command
    idx = hist.command.index("--max-items")
    assert hist.command[idx + 1] == "7"


def test_dry_run_never_harvests_wiki_or_loads_graph():
    stages = build_plan(
        from_date="2025-01-01",
        to_date="2026-08-25",
        apply=False,
    )
    wiki = next(s for s in stages if s.name == "gem-wiki-datalake")
    assert wiki.status == "SKIPPED"
    names = [s.name for s in stages]
    assert "graph-load-global" not in names
    assert "production-check" not in names


def test_optional_wiki_failure_does_not_block_required_stages(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    seen = []

    def fake(stage):
        seen.append(stage.name)
        if stage.name == "gem-wiki-datalake":
            stage.status = "FAILED"
            stage.return_code = 1
            stage.error = "network"
        else:
            stage.status = "SUCCESS"
            stage.return_code = 0
        return stage

    result = run_all_sources(
        from_date="2025-01-01",
        to_date="2026-08-25",
        apply=True,
        max_historical_items=1,
        executor=fake,
    )
    assert result.failed == 0
    assert result.warnings == 1
    assert "kazhydromet-historical" in seen
    assert "production-check" in seen


def test_required_failure_continues_independent_sources_but_skips_publication(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def fake(stage):
        if stage.name == "web-current-all":
            stage.status = "FAILED"
            stage.return_code = 1
            stage.error = "boom"
        else:
            stage.status = "SUCCESS"
            stage.return_code = 0
        return stage

    result = run_all_sources(
        from_date="2025-01-01",
        to_date="2026-08-25",
        apply=True,
        executor=fake,
    )
    assert result.failed == 1
    by_name = {stage.name: stage for stage in result.stages}
    assert by_name["kazhydromet-historical"].status == "SUCCESS"
    assert by_name["kazakhstan-hydro-gazetteer"].status == "SUCCESS"
    assert by_name["graph-build-global"].status == "SKIPPED"
    assert by_name["graph-load-global"].status == "SKIPPED"
    assert by_name["production-check"].status == "SKIPPED"
