from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_hydropost_application_view_exposes_stable_scope_contract() -> None:
    for relative in (
        "src/dwh/hydroposts_ibb.py",
        "src/dwh/temporal_views.py",
    ):
        source = (ROOT / relative).read_text(encoding="utf-8")
        assert "s.station_entity_id AS entity_id" in source
        assert "AS basin_code" in source
        assert "metadata->>'scope'" in source


def test_temporal_view_refresh_commits_ddl() -> None:
    source = (ROOT / "src/dwh/temporal_views.py").read_text(encoding="utf-8")
    assert "conn.commit()" in source
