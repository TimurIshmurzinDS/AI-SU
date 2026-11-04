"""Report/HTTP regression checks; small synthetic rasters are not EO evidence."""
from functools import partial
import io

import pytest

from backend.eo import archive_analysis as analysis, archive_jobs as jobs
from backend.eo.surface_area import surface_area_markdown
from backend.eo.test_archive_analysis import Archive, create, reader


@pytest.fixture
def three_scope_archive(tmp_path):
    components = {
        "BALKHASH_LAKE": "balkhash-search-envelope-5km-v1",
        "ILI_KAZAKHSTAN_RIVER": "ili-kazakhstan-search-corridor-1.5km-v1",
        "ILI_DELTA": "ili-delta-ramsar-west-analytical-envelope-v1",
    }
    root = tmp_path / "archive"
    for scope, component in components.items():
        job = create(root, scope, component, start="2023-10-21", end="2026-10-21")
        jobs.run_job(job, archive=Archive(), reader=reader)
    return root


def test_report_names_river_and_delta_as_separate_sections(three_scope_archive):
    lake = analysis.analyze_archive_surface_area(analysis.BALKHASH_ENTITY_ID,
        "2023-10-21", "2026-10-21", root=three_scope_archive)
    ili = analysis.analyze_archive_surface_area(analysis.ILI_ENTITY_ID,
        "2023-10-21", "2026-10-21", root=three_scope_archive)
    text = surface_area_markdown([lake, ili])
    assert "### Озеро Балхаш\n" in text
    assert "### Иле в пределах Казахстана\n" in text
    assert "### Дельта Иле\n" in text
    # Each human-readable section contains its own AOI, count and monthly evidence.
    for name, identifier in (
        ("Озеро Балхаш", "balkhash-search-envelope-5km-v1"),
        ("Иле в пределах Казахстана", "ili-kazakhstan-search-corridor-1.5km-v1"),
        ("Дельта Иле", "ili-delta-ramsar-west-analytical-envelope-v1"),
    ):
        section = text.split(f"### {name}\n", 1)[1].split("\n### ", 1)[0]
        assert identifier in section
        assert "37 из 37" in section
    assert "не прошли независимую научную валидацию" in text


def test_report_does_not_confuse_full_aoi_processing_with_full_waterbody_area(three_scope_archive):
    lake = analysis.analyze_archive_surface_area(analysis.BALKHASH_ENTITY_ID,
        "2023-10-21", "2026-10-21", root=three_scope_archive)
    ili = analysis.analyze_archive_surface_area(analysis.ILI_ENTITY_ID,
        "2023-10-21", "2026-10-21", root=three_scope_archive)

    text = surface_area_markdown([lake, ili])

    assert text.count("Полностью обработана запрошенная аналитическая зона") == 3
    assert text.count("это не площадь всего физического водного объекта") == 3
    assert "Полная согласованная аналитическая территория" not in text


def test_report_counts_comparable_months_separately_from_available_results(three_scope_archive):
    lake = analysis.analyze_archive_surface_area(analysis.BALKHASH_ENTITY_ID,
        "2023-10-21", "2026-10-21", root=three_scope_archive)
    summary = lake["series"][0]["summary"]
    assert summary["observed_months"] == 37
    assert summary["comparative_observed_months"] == 35
    text = surface_area_markdown([lake])
    assert "В сравнительную статистику включено месяцев: 35 из 37" in text


def test_report_keeps_slope_interval_assumptions_visible():
    from backend.eo import surface_area
    from backend.eo.test_surface_area import product
    products = [product(f"p-{i}", f"{2024 + i // 12}-{i % 12 + 1:02d}-15", 100 + i)
                for i in range(36)]
    result = surface_area.analyze_surface_area("ent_balkhash", "2024-01-01", "2026-12-31",
                                                products=products)
    assert result["series"][0]["trend_diagnostics"]["status"] == "AVAILABLE"
    text = surface_area_markdown([result])
    assert "автокорреляц" in text.lower()
    assert "границы классификации не являются доверительным интервалом" in text.lower()


def test_http_archive_contract_keeps_111_rows_three_scopes_and_real_pngs(three_scope_archive, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from PIL import Image
    from backend.auth.dependencies import get_current_user
    from backend.eo.routes import router

    # Relocate filesystem only; analysis, numeric verification and PNG rendering stay real.
    monkeypatch.setattr(analysis, "analyze_archive_surface_area",
                        partial(analysis.analyze_archive_surface_area, root=three_scope_archive))
    monkeypatch.setattr(analysis, "render_target_mask_png",
                        partial(analysis.render_target_mask_png, root=three_scope_archive))
    monkeypatch.setattr(analysis, "list_job_overviews",
                        partial(analysis.list_job_overviews, root=three_scope_archive))
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: object()
    with TestClient(app) as client:
        series = []
        for entity in (analysis.BALKHASH_ENTITY_ID, analysis.ILI_ENTITY_ID):
            response = client.get("/api/eo/surface-area-analysis", params={
                "entity_id": entity, "start": "2023-10-21", "end": "2026-10-21"})
            assert response.status_code == 200, response.text
            series.extend(response.json()["series"])
        assert {row["object_scope"] for row in series} == {
            "BALKHASH_LAKE", "ILI_KAZAKHSTAN_RIVER", "ILI_DELTA"}
        assert len(series) == 3
        assert all(len(row["monthly"]) == 37 for row in series)
        assert sum(len(row["monthly"]) for row in series) == 111
        assert len({row["series_id"] for row in series}) == 3
        for row in series:
            observed = next(x for x in row["observations"] if x["date"].startswith("2024-05"))
            response = client.get(observed["mask_tiles"][0]["url"])
            assert response.status_code == 200
            assert response.headers["content-type"] == "image/png"
            with Image.open(io.BytesIO(response.content)) as image:
                assert image.mode == "RGBA"
                assert image.getchannel("A").getextrema()[1] > 0
        response = client.get("/api/eo/full-extent/jobs")
        assert response.status_code == 200
        assert len(response.json()["items"]) == 3
        app.dependency_overrides.clear()
        assert client.get("/api/eo/full-extent/jobs").status_code in (401, 403)
