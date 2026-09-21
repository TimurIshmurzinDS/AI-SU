from src.orchestration.full_run import (
    build_plan,
)


def _names(plan):
    return [
        x.name
        for x in plan
    ]


def _flat(plan):
    return [
        item
        for stage in plan
        for item in stage.command
    ]


def test_v14_0_1_default_plan_is_incremental():
    plan = build_plan(
        apply=False,
        source=None,
        changed_only=False,
    )

    assert _names(plan) == [
        "source-registry-ingestion",
        "web-refresh-project",
        "web-assets-run",
        "promote-web-assets",
        "web-relations-canonical",
        "web-relations-graph",
        "ile-balkhash-scope-finalize",
    ]

    # Critical production invariant:
    #
    # recurring run-full must NOT invoke legacy
    # full web-project.
    assert (
        "web-project"
        not in _names(plan)
    )

    assert (
        "web-refresh"
        not in _names(plan)
    )


def test_v14_0_1_dry_run_forwards_no_apply():
    plan = build_plan(
        apply=False,
        source=None,
        changed_only=False,
    )

    assert (
        "--apply"
        not in _flat(plan)
    )


def test_v14_0_1_apply_forwards_apply():
    plan = build_plan(
        apply=True,
        source=None,
        changed_only=False,
    )

    for stage in plan:
        if stage.name == "graph-load-global":
            continue
        assert (
            "--apply"
            in stage.command
        )


def test_v14_0_1_changed_only_skips_child_assets():
    plan = build_plan(
        apply=False,
        source=None,
        changed_only=True,
    )

    assert _names(plan) == [
        "web-refresh-project",
        "web-relations-canonical",
        "web-relations-graph",
        "ile-balkhash-scope-finalize",
    ]

    assert (
        "web-assets-run"
        not in _names(plan)
    )

    assert (
        "promote-web-assets"
        not in _names(plan)
    )


def test_v14_0_1_source_scopes_acquisition():
    plan = build_plan(
        apply=False,
        source="kegoc",
        changed_only=False,
    )

    names = _names(plan)

    assert names == [
        "crawl:kegoc",
        "harvest:kegoc",
        "web-refresh-project",
        "web-assets-run",
        "promote-web-assets",
        "web-relations-canonical",
        "web-relations-graph",
    ]

    assert (
        "kegoc"
        in plan[0].command
    )

    assert (
        "kegoc"
        in plan[1].command
    )


def test_v14_0_1_no_legacy_full_projection_anywhere():
    cases = [
        dict(
            apply=False,
            source=None,
            changed_only=False,
        ),
        dict(
            apply=True,
            source=None,
            changed_only=False,
        ),
        dict(
            apply=False,
            source=None,
            changed_only=True,
        ),
        dict(
            apply=False,
            source="kegoc",
            changed_only=False,
        ),
    ]

    for kwargs in cases:
        plan = build_plan(
            **kwargs
        )

        assert (
            "web-project"
            not in _names(plan)
        )
