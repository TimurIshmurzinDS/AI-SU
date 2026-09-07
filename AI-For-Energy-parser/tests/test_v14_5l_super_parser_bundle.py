from src.orchestration.datainfoparse_tail import (
    build_tail_commands,
    resolve_datainfoparse_input,
    resolve_datainfoparse_zip,
)


def test_dry_run_only_runs_bundle(monkeypatch):
    monkeypatch.delenv(
        "DATAINFOPARSE_ZIP",
        raising=False,
    )
    stages = build_tail_commands(
        "bundle.zip",
        apply=False,
    )
    assert [
        stage.name
        for stage in stages
    ] == [
        "datainfoparse-bundle",
    ]
    assert "--apply" not in stages[0].command


def test_apply_finalizes_both_databases():
    stages = build_tail_commands(
        "bundle.zip",
        apply=True,
    )
    assert [
        stage.name
        for stage in stages
    ] == [
        "datainfoparse-bundle",
        "datainfoparse-reconcile",
        "temporal-views-refresh",
        "energy-dwh-sync",
        "graph-build-final",
        "graph-load-final",
        "production-check-final",
    ]
    assert "--apply" in stages[0].command


def test_bundle_ocr_is_opt_in():
    stages = build_tail_commands(
        "bundle.zip",
        apply=True,
        ocr_scanned=True,
    )
    assert "--ocr-scanned" in stages[0].command


def test_hydroposts_are_part_of_apply_tail_when_available():
    stages = build_tail_commands(
        "bundle.zip",
        apply=True,
        hydroposts_path="HydroPosts_IBB.zip",
    )
    names = [stage.name for stage in stages]
    assert names.index("hydroposts-ibb-import") < names.index("energy-dwh-sync")


def test_hydro_registry_is_part_of_apply_tail_when_available():
    stages = build_tail_commands(
        "bundle.zip",
        apply=True,
        hydro_registry_path="Сводная.xlsx",
    )
    names = [stage.name for stage in stages]
    assert names.index("kz-hydro-registry-import") < names.index("energy-dwh-sync")


def test_repository_root_is_auto_detected_as_datainfoparse_input(tmp_path):
    (tmp_path / "DataAugust.xlsx").write_bytes(b"xlsx")
    assert resolve_datainfoparse_input(None, search_root=tmp_path) == str(tmp_path.resolve())


def test_hydropost_only_tail_is_supported():
    stages = build_tail_commands(
        None,
        apply=True,
        hydroposts_path="HydroPosts_IBB.zip",
    )
    assert stages[0].name == "hydroposts-ibb-import"
    assert stages[-1].name == "production-check-final"


def test_env_bundle_path(monkeypatch):
    monkeypatch.setenv(
        "DATAINFOPARSE_ZIP",
        r"C:\\data\\datainfoparse.zip",
    )
    assert resolve_datainfoparse_zip(
        None
    ).endswith(
        "datainfoparse.zip"
    )
