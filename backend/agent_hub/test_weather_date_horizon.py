from __future__ import annotations

from backend.agent_hub.semantic_query_engine import (
    QueryFrame,
    Subtask,
    _forecast,
    _parse_target_dates_iso,
)


def test_parse_target_dates_supports_russian_months_and_ranges():
    assert _parse_target_dates_iso("прогноз погоды в алматы на 15 декабря 2026 год", "2026-12-02") == [
        "2026-12-15"
    ]
    assert _parse_target_dates_iso("прогноз погоды в алматы на 03.12.2026 12.12.2026", "2026-12-02") == [
        "2026-12-03",
        "2026-12-12",
    ]
    assert _parse_target_dates_iso("прогноз в алматы на 5 декабря", "2026-12-02") == [
        "2026-12-05"
    ]


def _fake_station():
    return {
        "station_id": "36870",
        "station_name": "Алматы (Камен.плато)",
        "region_ru": "Балхаш-Алакольский бассейн (Казгидромет)",
        "in_balkhash_alakol_basin": True,
        "latitude": 43.2,
        "longitude": 76.9,
        "base_date": "2026-12-02",
        "valid_date_24h": "2026-12-03",
        "valid_date_48h": "2026-12-04",
        "valid_date_72h": "2026-12-05",
        "tavg_24h_c": -6.7,
        "tmin_24h_c": -9.9,
        "tmax_24h_c": -4.6,
        "prcp_24h_mm": 9.83,
        "wspd_24h_ms": 2.43,
        "rhum_24h_pct": 97.7,
        "pres_24h_hpa": 1022.4,
        "sky_state_24h": "Осадки / Туман",
        "precip_phase_24h": "Снег",
        "daily_7d": [
            {"date": "2026-12-03", "tavg_c": -6.7, "tmin_c": -9.9, "tmax_c": -4.6, "prcp_mm": 9.83, "wspd_ms": 2.4, "rhum_pct": 97.0},
            {"date": "2026-12-04", "tavg_c": -8.6, "tmin_c": -11.2, "tmax_c": -6.6, "prcp_mm": 3.38, "wspd_ms": 2.1, "rhum_pct": 91.0},
            {"date": "2026-12-05", "tavg_c": -12.0, "tmin_c": -14.1, "tmax_c": -9.9, "prcp_mm": 1.14, "wspd_ms": 1.9, "rhum_pct": 88.0},
            {"date": "2026-12-06", "tavg_c": -9.5, "tmin_c": -13.4, "tmax_c": -7.3, "prcp_mm": 0.16, "wspd_ms": 1.5, "rhum_pct": 84.0},
            {"date": "2026-12-07", "tavg_c": -7.1, "tmin_c": -11.0, "tmax_c": -4.2, "prcp_mm": 0.0, "wspd_ms": 1.6, "rhum_pct": 79.0},
            {"date": "2026-12-08", "tavg_c": -5.4, "tmin_c": -9.5, "tmax_c": -2.1, "prcp_mm": 0.2, "wspd_ms": 1.8, "rhum_pct": 80.0},
        ],
    }


def _run_forecast(monkeypatch, question: str):
    from backend.weather import ai_su_ml
    from backend.weather import service as weather_service

    monkeypatch.setattr(weather_service, "forecast_capabilities", lambda: {"models": []})
    monkeypatch.setattr(ai_su_ml, "model_summary", lambda: {"benchmarks_test_2025_2026": {}, "active_alert_summary": {}})
    monkeypatch.setattr(ai_su_ml, "list_station_forecasts", lambda limit=150: {"items": [_fake_station()]})
    monkeypatch.setattr(ai_su_ml, "multi_model_daily_at_point", lambda lat, lon: {"consensus_daily": []})

    task = Subtask(task_id="t1", semantic_type="forecast", operation="query", domain="forecast")
    frame = QueryFrame(
        question=question,
        normalized=question.casefold().replace("ё", "е"),
        domains=("forecast",),
        operations=("query",),
        metrics=(),
        years=(2026,),
        quarters=(),
        entities=(),
    )
    return _forecast(task, frame)


def test_out_of_horizon_russian_date_reports_unavailable(monkeypatch):
    res = _run_forecast(monkeypatch, "Прогноз погоды в Алматы на 15 декабря 2026 год")
    headline = res.human_summary["headline"]
    bullets = res.human_summary["bullets"]
    assert res.coverage.get("horizon_status") == "OUT_OF_HORIZON"
    assert "15.12.2026" in headline
    assert "недоступен" in headline.casefold()
    assert any("15.12.2026" in b and "03.12.2026–08.12.2026" in b for b in bullets)


def test_partial_date_range_shows_available_days_and_explicit_horizon_cutoff(monkeypatch):
    res = _run_forecast(monkeypatch, "Прогноз погоды в Алматы на 03.12.2026 12.12.2026")
    headline = res.human_summary["headline"]
    bullets = res.human_summary["bullets"]
    assert "03.12.2026–08.12.2026" in headline
    assert any("частично выходит" in b and "12.12.2026" in b for b in bullets)
    assert any("07.12.2026" in b and "08.12.2026" in b for b in bullets)


def test_compound_weather_and_hydropower_query_answers_both_domains():
    from backend.agent_hub.semantic_query_engine import answer

    q = (
        "Дай прогноз погоды по Атырау на сегодня. "
        "Также дай аналлиз гидроэнергетического потенцилаа иле балхашского бассейа"
    )
    res = answer(q)
    report = res["report"]
    assert "## 1. Прогноз погоды: Atyray" in report
    assert "## 2. 4-уровневый водно-энергетический потенциал" in report
    # Weather section must stay scoped to Atyrau and not leak Almaty/Balkhash station from the hydropower sentence
    weather_section = report.split("## 2.")[0]
    assert "Atyray" in weather_section
    assert "Aлматы (Балхаш-Алакольский" not in weather_section
    # Hydropower section must include detailed per-plant, CMIP6, and optimization breakdown
    hydro_section = report.split("## 2.")[1]
    assert "Капшагайская ГЭС" in hydro_section
    assert "CMIP6" in hydro_section
    assert "SLSQP" in hydro_section

