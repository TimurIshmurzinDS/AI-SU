from datetime import date
import pytest

from backend.agent_hub.river_water_statistics import (
    matches_water_statistics, resolve_exact_river, annual_comparison, period_bounds,
)


def test_readable_overview_distinguishes_full_year_from_partial_series():
    from backend.agent_hub.river_water_statistics import readable_overview
    rows = [dict(entity_id='a',parameter_name='discharge',year=2024,valid_days=366,expected_days=366),
            dict(entity_id='b',parameter_name='discharge',year=2024,valid_days=300,expected_days=366)]
    result = readable_overview('Иле',rows,3,date(2024,1,1),date(2024,12,31))
    assert '2024 год' in result
    assert '1 из 2' in result
    assert 'неполным' in result
    assert 'average_discharge' not in result


def test_statistics_intent_is_not_inventory():
    assert matches_water_statistics('дай оценку по водной статистике реки Иле')
    assert matches_water_statistics('Как менялся расход реки Иле?')
    assert not matches_water_statistics('перечисли все реки бассейна')
    assert not matches_water_statistics('статистика количества объектов базы')


@pytest.mark.parametrize('question', [
    'дай оценку водных показателей по реке Иле, дай графики, таблицы, подробную аналатическую информацию',
    'Оцени водные показатели реки Каратал: таблица и графики за 2024 год',
    'Покажи динамику расхода реки Иле из БД в таблице и на графике',
    'Перечисли месячные средние расходы реки Иле в таблице',
    'Дай анализ реки Иле, количество дней с измерениями и графики уровней',
    'Assess water indicators for river Ile with charts and tables',
])
def test_analytical_river_output_formats_do_not_turn_request_into_inventory(question):
    assert matches_water_statistics(question)


@pytest.mark.parametrize('question', [
    'Какие таблицы есть в базе данных?',
    'Перечисли таблицы БД по рекам',
    'Дай статистику количества объектов базы',
    'Сколько записей в таблице уровней воды?',
    'Покажи список рек в базе данных',
    'List database tables for river statistics',
])
def test_actual_database_inventory_does_not_enter_river_statistics(question):
    assert not matches_water_statistics(question)


def test_named_river_statistics_without_water_noun_enters_identity_resolution():
    question = 'дай среднюю статистику по Иле за 2024 год'
    assert matches_water_statistics(question)
    assert resolve_exact_river(question, [dict(entity_id='ile', canonical_name='Ile', alias='Иле')])['entity_id'] == 'ile'
    assert period_bounds(question, None) == (date(2024, 1, 1), date(2024, 12, 31))
    assert matches_water_statistics('средние показатели по Иле за 2024')
    assert matches_water_statistics('average statistics for Ile in 2024')
    assert not matches_water_statistics('статистика количества объектов базы')


def test_daily_means_do_not_mix_instantaneous_or_unspecified_grain_facts():
    from backend.agent_hub.river_water_statistics import DAILY_SQL
    assert "f.domain='hydrology'" in DAILY_SQL
    assert "f.canonical_metadata->>'source_name'='kazhydromet-public-hydro-history'" in DAILY_SQL


def test_exact_alias_does_not_select_tributaries_or_ambiguous_rivers():
    rows = [dict(entity_id='ile', canonical_name='Ile', alias='Иле'),
            dict(entity_id='arm', canonical_name='Иле, рукав Жидели', alias=None)]
    assert resolve_exact_river('статистика реки Иле', rows)['entity_id'] == 'ile'
    assert resolve_exact_river('статистика реки Иле, рукав Жидели', rows)['entity_id'] == 'arm'
    assert resolve_exact_river('Иле и Каратал', rows + [dict(entity_id='k', canonical_name='Каратал')]) is None
    assert resolve_exact_river('Иле', rows + [dict(entity_id='other', canonical_name='Иле')]) is None


def test_comparison_requires_full_same_station_parameter_unit_consecutive_years():
    rows = [dict(year=2023, valid_days=365, expected_days=365, average_value=100),
            dict(year=2024, valid_days=366, expected_days=366, average_value=120),
            dict(year=2026, valid_days=1, expected_days=365, average_value=200)]
    assert annual_comparison(rows)['change_percent'] == 20
    assert annual_comparison([rows[0], {**rows[1], 'valid_days': 365}]) is None
    assert annual_comparison([rows[0], {**rows[1], 'year': 2025}]) is None


def test_explicit_period_preserved():
    assert period_bounds('расход Иле 2020–2024', None) == (date(2020, 1, 1), date(2024, 12, 31))
    assert period_bounds('Иле', {'start': '2024-06-01', 'end': '2024-06-30'}) == (date(2024, 6, 1), date(2024, 6, 30))
    assert period_bounds('Иле 2024-06-01 — 2024-06-30', None) == (date(2024, 6, 1), date(2024, 6, 30))
