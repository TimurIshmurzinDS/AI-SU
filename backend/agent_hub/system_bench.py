"""Production semantic-planner benchmark; independent from research FINAL TEST."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class BenchCase:
    category: str
    question: str
    operations: frozenset[str]
    subjects: frozenset[str]


def _family(category: str, questions: list[str], operations: set[str], subjects: set[str]) -> list[BenchCase]:
    return [BenchCase(category, question, frozenset(operations), frozenset(subjects)) for question in questions]


SYSTEM_BENCH: list[BenchCase] = sum([
    _family("river_inventory", [
        "Какие реки есть в Иле-Балхашском бассейне?", "Перечисли доступные реки бассейна.",
        "Покажи речные объекты, которые знает платформа.", "Бассейн бойынша қандай өзендер бар?",
        "List the rivers represented in the basin dataset.",
    ], {"LIST"}, {"river"}),
    _family("hpp_inventory", [
        "Какие ГЭС есть в наборе данных?", "Покажи список гидроэлектростанций.",
        "Что за гидроэнергетические объекты представлены?", "Қандай ГЭС нысандары бар?",
        "List all hydropower plants available in the platform.",
    ], {"LIST"}, {"hpp"}),
    _family("capacity_ranking", [
        "Какая ГЭС имеет наибольшую подтверждённую мощность?", "Отсортируй ГЭС по мощности.",
        "Покажи крупнейшие станции по установленной мощности.", "Қуаты ең жоғары ГЭС қайсы?",
        "Rank hydropower plants by installed capacity.",
    ], {"RANK"}, {"hpp"}),
    _family("generation_temporal", [
        "Как менялась квартальная выработка ГЭС?", "Сравни генерацию между кварталами.",
        "Покажи временной ряд выработки по кварталам.", "Тоқсандық генерация динамикасын көрсет.",
        "Compare quarterly hydropower generation over time.",
    ], {"COMPARE"}, {"generation"}),
    _family("station_ranking", [
        "На каком гидропосте больше всего наблюдений?", "Ранжируй гидропосты по числу измерений.",
        "Где самое плотное покрытие наблюдениями?", "Бақылау саны ең көп гидропостты тап.",
        "Rank hydrological stations by observation count.",
    ], {"RANK"}, {"hydrological_station"}),
    _family("annual_hydrology", [
        "Сделай анализ водных ресурсов за 2025 год.", "Что известно о гидрологии в 2025 году?",
        "Дай годовой обзор уровней и расходов воды за 2025.", "2025 жылғы су ресурстарын талда.",
        "Summarize hydrology observations for 2025.",
    ], {"OVERVIEW"}, {"hydrology_observation"}),
    _family("hpp_river_topology", [
        "Какие ГЭС связаны с подтверждёнными реками?", "Покажи пары ГЭС и рек.",
        "На каких реках расположены гидроэлектростанции?", "ГЭС пен өзен байланыстарын көрсет.",
        "Which hydropower plants have source-backed river relations?",
    ], {"RELATION"}, {"hpp", "river"}),
    _family("statistical_association", [
        "Есть ли связь между выработкой ГЭС и расходом воды?", "Покажи корреляцию генерации и расхода.",
        "Сколько периодов сопоставлено для Pearson correlation?", "Генерация мен су шығынының корреляциясы бар ма?",
        "Is hydropower generation statistically associated with river discharge?",
    ], {"STATISTICAL_ASSOCIATION"}, {"hpp_hydrology"}),
    _family("impact", [
        "Каков импакт ГЭС на расход воды?", "Что можно доказать о влиянии ГЭС на гидрологию?",
        "Оцени воздействие работы ГЭС на расход.", "ГЭС су шығынына қалай әсер етеді?",
        "Assess the impact of hydropower plants on discharge.",
    ], {"IMPACT_ANALYSIS"}, {"hpp_hydrology"}),
    _family("dataset_profile", [
        "Сделай анализ датасета.", "Насколько много ты знаешь о наборе данных?",
        "Дай профиль данных платформы.", "Деректер жиынтығына шолу жаса.",
        "Profile the platform dataset and its main layers.",
    ], {"DATASET_PROFILE"}, {"dataset"}),
    _family("provenance", [
        "Какие источники данных используются?", "Покажи происхождение данных.",
        "Из каких документов получены факты?", "Деректердің дереккөздерін көрсет.",
        "Describe the dataset provenance and registered sources.",
    ], {"PROVENANCE"}, {"source"}),
    _family("spatial", [
        "Какие объекты имеют координаты на карте?", "Покажи пространственное покрытие ГЭС и постов.",
        "Где есть валидированная геометрия?", "Картадағы координаттары бар нысандарды көрсет.",
        "Report GIS coordinate and geometry coverage.",
    ], {"SPATIAL_LOOKUP"}, {"gis"}),
    _family("water_quality", [
        "Что есть по качеству воды?", "Какие параметры загрязнения воды доступны?",
        "Покажи покрытие наблюдений качества воды.", "Су сапасы бойынша қандай деректер бар?",
        "Summarize available water-quality measurements.",
    ], {"OVERVIEW"}, {"water_quality"}),
    _family("reservoir_inventory", [
        "Какие водохранилища есть в бассейне?", "Перечисли канонические водохранилища.",
        "Что известно о резервуарах бассейна?", "Қандай су қоймалары бар?",
        "List reservoirs in the basin scope.",
    ], {"LIST"}, {"reservoir"}),
    _family("lake_inventory", [
        "Какие озёра представлены в данных?", "Покажи список озёр бассейна.",
        "Есть ли канонические озёрные объекты?", "Бассейнде қандай көлдер бар?",
        "List canonical lakes in the basin dataset.",
    ], {"LIST"}, {"lake"}),
    _family("units", [
        "В каких единицах измеряются выработка и расход воды?", "Покажи units генерации и discharge.",
        "Какие единицы у показателей ГЭС и гидрологии?", "Генерация мен су шығынының өлшем бірліктері қандай?",
        "What units are used for generation and river discharge?",
    ], {"UNIT"}, {"generation", "hydrology_observation"}),
    _family("gaps", [
        "Где основные пробелы в данных?", "Какие объекты покрыты хуже всего?",
        "Покажи gaps по ГЭС и гидропостам.", "Деректердегі негізгі олқылықтарды көрсет.",
        "Identify the main data coverage gaps.",
    ], {"GAP_ANALYSIS"}, {"platform"}),
    _family("water_overview", [
        "Расскажи вообще про водные ресурсы платформы.", "Что у нас есть по гидрологии?",
        "Дай общий обзор рек, постов и наблюдений.", "Су ресурстары туралы жалпы шолу бер.",
        "Give an overview of water resources and monitoring coverage.",
    ], {"OVERVIEW"}, {"hydrology_observation"}),
    _family("tariff", [
        "Какие тарифные данные есть по ГЭС?", "Покажи тарифы гидроэлектростанций.",
        "В каких единицах представлены тарифы?", "ГЭС тарифтері туралы не белгілі?",
        "Summarize hydropower tariff records.",
    ], {"DESCRIBE"}, {"tariff"}),
    _family("workforce", [
        "Какие данные есть о рабочих местах на ГЭС?", "Покажи workforce по гидроэнергетике.",
        "Сколько рабочих мест отражено в источниках?", "ГЭС жұмыс орындары туралы деректерді көрсет.",
        "Summarize hydropower workforce facts.",
    ], {"DESCRIBE"}, {"workforce"}),
], [])


assert len(SYSTEM_BENCH) == 100
