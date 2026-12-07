"""Machine-readable semantic catalog for the production Decision Agent.

The catalog is the boundary between an LLM plan (what the user requests) and
approved deterministic retrieval (how the platform obtains it).  It contains
no user-phrase handlers and grants no arbitrary SQL/SPARQL capability.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


OPERATIONS = frozenset({
    "LIST", "DESCRIBE", "COUNT", "SEARCH", "FILTER", "RANK", "MAX", "MIN",
    "AVG", "SUM", "AGGREGATE", "GROUP_BY", "COMPARE", "TREND", "TIME_SERIES",
    "COVERAGE", "RELATION", "TOPOLOGY", "STATISTICAL_ASSOCIATION",
    "IMPACT_ANALYSIS", "GAP_ANALYSIS", "DATASET_PROFILE", "PROVENANCE",
    "SPATIAL_LOOKUP", "SPATIAL_RELATION", "EO_LOOKUP", "FORECAST", "OVERVIEW", "UNIT",
})
RELATIONS = frozenset({
    "LOCATED_ON", "USES_RESERVOIR", "LOCATED_IN", "TRIBUTARY_OF", "FLOWS_INTO",
    "OBSERVES", "HAS_OBSERVATION_SUMMARY", "WITHIN_BASIN", "LINKED_STATION",
})

SUBJECTS = frozenset({
    "river", "lake", "reservoir", "hydrological_station",
    "hydrology_observation", "hpp", "generation", "capacity", "tariff",
    "workforce", "water_quality", "region", "source", "document", "gis",
    "eo", "forecast", "dataset", "knowledge_graph", "platform", "hpp_hydrology",
    "hydropower_potential",
})

# Multilingual labels are catalog vocabulary, not intent handlers.  They are
# shared by the LLM planner, vector recovery and entity resolution.
CONCEPT_ALIASES: dict[str, tuple[str, ...]] = {
    "hpp": ("ГЭС", "гидроэлектростанция", "hydropower plant", "HPP"),
    "river": ("река", "реки", "өзен", "river"),
    "lake": ("озеро", "озёра", "көл", "lake"),
    "reservoir": ("водохранилище", "су қоймасы", "reservoir"),
    "hydrological_station": ("гидропост", "гидрологическая станция", "hydropost"),
    "hydrology_observation": ("гидролог", "водные ресурс", "расход воды", "уровень воды", "water observation", "hydrology"),
    "generation": ("выработка", "генерация", "generation"),
    "capacity": ("мощность", "установленная мощность", "capacity"),
    "hpp_hydrology": ("связь ГЭС и воды", "выработка и расход", "HPP hydrology"),
    "dataset": ("датасет", "набор данных", "dataset"),
    "gis": ("карта", "геометрия", "координаты", "GIS"),
    "eo": ("спутниковые данные", "Copernicus", "EO"),
    "forecast": (
        "прогноз", "погода", "GFS", "IFS", "AIFS", "ICON", "AI-SU Fusion",
        "forecast", "weather", "температура", "осадки", "дождь", "снег",
        "мокрый снег", "заморозки", "метель", "гололёд", "гололед", "жара",
        "мороз", "туман", "ветер", "давление", "ауа райы", "жаңбыр", "қар",
    ),
    "source": ("источник", "provenance", "source"),
    "water_quality": ("качество воды", "water quality"),
    "tariff": ("тариф", "tariff"),
    "workforce": ("персонал", "рабочие места", "workforce"),
    "platform": ("платформа", "пробелы в данных", "data gaps", "coverage gaps"),
    "hydropower_potential": (
        "гидроэнергетический потенциал", "гидропотенциал", "водно-энергетический потенциал",
        "водно-энергетическом потенциале", "энергетический потенциал", "потенциал ГЭС",
        "расчет потенциала", "расчёт потенциала", "hydropower potential",
        "hydro potential", "LCOE", "FDC", "P90", "су энергетикалық әлеует",
    ),
}

# Natural-language labels are indexed as complete semantic documents.  They
# are deliberately kept in the catalog (rather than scattered through route
# code) so new wording changes retrieval candidates, never executable access.
CONCEPT_SEARCH_LABELS: dict[str, tuple[str, ...]] = {
    **CONCEPT_ALIASES,
    "river": (*CONCEPT_ALIASES["river"], "реке", "реку", "рекой", "по реке"),
    "dataset": (*CONCEPT_ALIASES["dataset"], "данные платформы", "профиль данных", "деректер жиынтығы", "деректерге шолу"),
    "platform": (*CONCEPT_ALIASES["platform"], "олқылық", "негізгі олқылықтар", "покрытие данных"),
    "hydrology_observation": (
        *CONCEPT_ALIASES["hydrology_observation"],
        "су ресурстары", "уровни и расходы воды", "водные наблюдения",
        "водных", "водные показатели", "водных показателей", "водной статистик",
    ),
    "hydrological_station": (*CONCEPT_ALIASES["hydrological_station"], "покрытие наблюдениями", "плотность наблюдений", "станции мониторинга"),
    "lake": (*CONCEPT_ALIASES["lake"], "озёрный объект", "озерный объект", "көлдер"),
    "source": (*CONCEPT_ALIASES["source"], "дереккөз", "дереккөздер", "источники данных", "происхождение фактов"),
    "document": ("документ", "документы", "source document", "source asset", "исходный файл"),
    "workforce": (*CONCEPT_ALIASES["workforce"], "жұмыс орны", "жұмыс орындары", "employment", "jobs"),
    "water_quality": (*CONCEPT_ALIASES["water_quality"], "наблюдения качества воды", "су сапасы"),
}

OPERATION_SEARCH_LABELS: dict[str, tuple[str, ...]] = {
    "LIST": ("список", "перечисли", "какие есть", "покажи объекты", "list", "тізім", "қандай бар"),
    "DESCRIBE": ("описание", "что известно", "расскажи", "describe", "summarize", "туралы деректер"),
    "OVERVIEW": ("обзор", "общий обзор", "анализ", "overview", "summary", "шолу", "талдау"),
    "DATASET_PROFILE": ("анализ датасета", "профиль данных", "dataset profile", "profile dataset", "деректер жиынтығына шолу"),
    "PROVENANCE": ("происхождение", "источник", "источники данных", "документы фактов", "provenance", "дереккөз"),
    "RELATION": ("связь объектов", "связаны", "расположены на", "relation", "located on", "байланыс"),
    "RANK": ("ранжируй", "больше всего", "самый", "наибольший", "rank", "ең көп", "ең жоғары", "плотное покрытие"),
    "COMPARE": ("сравни", "разница", "compare", "салыстыр"),
    "TIME_SERIES": ("временной ряд", "динамика", "по времени", "time series"),
    "UNIT": ("единица измерения", "единицы", "unit", "units", "өлшем бірлігі", "өлшем бірліктері"),
    "COVERAGE": ("покрытие", "coverage", "қамту"),
    "GAP_ANALYSIS": ("пробелы", "не хватает", "gaps", "coverage gaps", "олқылық", "олқылықтар"),
    "STATISTICAL_ASSOCIATION": ("корреляция", "статистическая связь", "pearson", "correlation"),
    "IMPACT_ANALYSIS": ("влияние", "воздействие", "импакт", "impact", "effect", "әсер"),
    "SPATIAL_LOOKUP": ("карта", "координаты", "геометрия", "spatial", "gis"),
    "FORECAST": ("прогноз", "погода", "погоды", "температура", "осадки", "дождь", "снег", "заморозки", "метель", "ветер", "forecast", "weather", "ауа райы"),
}

METRIC_ALIASES: dict[str, tuple[str, ...]] = {
    "capacity": ("мощност", "capacity", "мвт"),
    "generation": ("выработ", "генерац", "generation"),
    "discharge": ("расход", "discharge", "су шығыны"),
    "water_level": ("уров", "water level", "су деңгейі"),
    "inflow": ("приток", "inflow"),
    "release": ("сброс", "release"),
    "observation_count": ("число наблюден", "количество измерен", "observation count"),
    "tariff": ("тариф", "tariff"),
    "workforce": ("рабочих мест", "персонал", "workforce"),
    "water_quality": ("качеств воды", "water quality", "су сапасы"),
    "pearson_correlation": ("корреляц", "pearson", "correlation"),
    "paired_period_count": ("сопоставленн", "paired period", "paired quarter"),
    "spatial_coverage": ("пространственн покрыт", "geometry coverage", "coordinate coverage"),
}


@dataclass(frozen=True)
class MetricSpec:
    name: str
    physical_field: str | None
    canonical_unit: str | None
    subjects: tuple[str, ...]


METRICS: dict[str, MetricSpec] = {
    "capacity": MetricSpec("capacity", "capacity_mw", "MW", ("hpp", "capacity")),
    "generation": MetricSpec("generation", "generation_value", None, ("hpp", "generation")),
    "discharge": MetricSpec("discharge", "value_numeric", "m3/s", ("hydrology_observation", "hpp_hydrology")),
    "water_level": MetricSpec("water_level", "value_numeric", None, ("hydrology_observation", "hpp_hydrology")),
    "inflow": MetricSpec("inflow", "value_numeric", None, ("hydrology_observation", "reservoir", "hpp_hydrology")),
    "release": MetricSpec("release", "value_numeric", None, ("hydrology_observation", "reservoir", "hpp_hydrology")),
    "observation_count": MetricSpec("observation_count", None, "count", ("hydrological_station", "hydrology_observation")),
    "pearson_correlation": MetricSpec("pearson_correlation", "pearson_correlation", None, ("hpp_hydrology",)),
    "paired_period_count": MetricSpec("paired_period_count", "paired_quarter_count", "count", ("hpp_hydrology",)),
    "tariff": MetricSpec("tariff", "tariff_value", None, ("hpp", "tariff")),
    "workforce": MetricSpec("workforce", "total_jobs", "jobs", ("hpp", "workforce")),
    "water_quality": MetricSpec("water_quality", "value_numeric", None, ("water_quality",)),
    "source_count": MetricSpec("source_count", None, "count", ("source", "dataset", "platform")),
    "spatial_coverage": MetricSpec("spatial_coverage", None, "count", ("gis", "platform")),
}


@dataclass(frozen=True)
class CatalogEntry:
    concept: str
    authoritative_sources: tuple[str, ...]
    fields: tuple[str, ...]
    date_field: str | None
    entity_key: str | None
    operations: tuple[str, ...]
    provenance: bool
    spatial: bool


CATALOG: dict[str, CatalogEntry] = {
    "river": CatalogEntry("river", ("vw_hydro_scope_entities", "GraphDB LOCATED_ON/FLOWS_INTO/TRIBUTARY_OF"), ("canonical_name", "status", "scope_name"), None, "entity_id", ("LIST", "COUNT", "SEARCH", "DESCRIBE", "RELATION", "TOPOLOGY", "SPATIAL_LOOKUP", "COVERAGE"), True, True),
    "lake": CatalogEntry("lake", ("vw_hydro_scope_entities", "spatial registry"), ("canonical_name", "status", "scope_name"), None, "entity_id", ("LIST", "COUNT", "SEARCH", "DESCRIBE", "RELATION", "SPATIAL_LOOKUP", "COVERAGE"), True, True),
    "reservoir": CatalogEntry("reservoir", ("vw_hydro_scope_entities", "vw_hydropower_topology", "spatial registry"), ("canonical_name", "status", "scope_name"), None, "entity_id", ("LIST", "COUNT", "SEARCH", "DESCRIBE", "RELATION", "SPATIAL_LOOKUP", "COVERAGE"), True, True),
    "hydrological_station": CatalogEntry("hydrological_station", ("dim_hydrological_station", "vw_hydropost_observations"), ("station_name", "water_object_name", "latitude", "longitude", "observation_count"), "observation_date", "entity_id", ("LIST", "COUNT", "SEARCH", "FILTER", "DESCRIBE", "RANK", "MAX", "MIN", "COVERAGE", "SPATIAL_LOOKUP"), True, True),
    "hydrology_observation": CatalogEntry("hydrology_observation", ("fact_observation", "vw_hydropost_observations"), ("parameter_name", "value_numeric", "unit", "observation_date", "station_name"), "observation_date", "observation_id", ("DESCRIBE", "COUNT", "FILTER", "AVG", "MIN", "MAX", "AGGREGATE", "GROUP_BY", "COMPARE", "TREND", "TIME_SERIES", "COVERAGE", "OVERVIEW", "UNIT"), True, False),
    "hpp": CatalogEntry("hpp", ("dim_energy_facility", "vw_hydropower_topology", "GraphDB LOCATED_ON/USES_RESERVOIR"), ("facility_name", "capacity_mw", "status", "river_name", "reservoir_name", "region_name"), None, "facility_id", ("LIST", "COUNT", "SEARCH", "FILTER", "DESCRIBE", "RANK", "MAX", "MIN", "RELATION", "TOPOLOGY", "COVERAGE", "SPATIAL_LOOKUP", "OVERVIEW"), True, True),
    "generation": CatalogEntry("generation", ("vw_hydropower_generation_registry",), ("station_name", "year", "quarter", "generation_value", "generation_unit", "unit_status"), "year/quarter", "station_name", ("DESCRIBE", "COUNT", "FILTER", "AVG", "MIN", "MAX", "SUM", "AGGREGATE", "GROUP_BY", "COMPARE", "TREND", "TIME_SERIES", "COVERAGE", "UNIT"), True, False),
    "capacity": CatalogEntry("capacity", ("vw_hydropower_topology",), ("facility_name", "capacity_mw"), None, "facility_name", ("DESCRIBE", "RANK", "MAX", "MIN", "AVG", "COVERAGE"), True, False),
    "hpp_hydrology": CatalogEntry("hpp_hydrology", ("bridge_hpp_hydrology_station", "vw_hpp_hydrology_quarterly_association"), ("hpp_name", "station_name", "paired_quarter_count", "pearson_correlation", "period_start", "period_end"), "period_start/period_end", "hpp_name/station_name", ("RELATION", "TOPOLOGY", "STATISTICAL_ASSOCIATION", "IMPACT_ANALYSIS", "COVERAGE", "DESCRIBE"), True, False),
    "tariff": CatalogEntry("tariff", ("vw_hydropower_tariff_registry",), ("station_name", "tariff_value", "tariff_unit", "unit_status"), None, "station_name", ("LIST", "DESCRIBE", "AVG", "MIN", "MAX", "COVERAGE"), True, False),
    "workforce": CatalogEntry("workforce", ("vw_hydropower_workforce_registry",), ("station_name", "female_jobs", "male_jobs", "total_jobs"), None, "station_name", ("LIST", "DESCRIBE", "SUM", "AVG", "COVERAGE"), True, False),
    "water_quality": CatalogEntry("water_quality", ("fact_observation", "dim_parameter"), ("parameter_name", "value_numeric", "unit", "observation_date"), "observation_date", "observation_id", ("LIST", "DESCRIBE", "COUNT", "AVG", "MIN", "MAX", "TREND", "TIME_SERIES", "COVERAGE", "OVERVIEW"), True, False),
    "source": CatalogEntry("source", ("dim_source", "fact_provenance", "source registry"), ("source_name", "source_type", "base_url"), None, "source_id", ("LIST", "COUNT", "DESCRIBE", "PROVENANCE", "COVERAGE"), True, False),
    "dataset": CatalogEntry("dataset", ("PostgreSQL catalog", "GraphDB named graphs", "spatial registry", "source registry"), ("tables", "views", "entities", "observations", "triples", "coverage"), None, None, ("DATASET_PROFILE", "OVERVIEW", "COUNT", "COVERAGE", "GAP_ANALYSIS", "DESCRIBE"), True, True),
    "knowledge_graph": CatalogEntry("knowledge_graph", ("GraphDB named graphs",), ("semantic_triples", "provenance_triples"), None, None, ("COUNT", "DESCRIBE", "OVERVIEW", "COVERAGE", "RELATION", "TOPOLOGY"), True, False),
    "gis": CatalogEntry("gis", ("spatial registry", "QGIS publication"), ("geometry_role", "geometry_type", "validation_status"), None, "canonical_entity_id", ("SPATIAL_LOOKUP", "SPATIAL_RELATION", "COVERAGE", "OVERVIEW"), True, True),
    "eo": CatalogEntry("eo", ("Copernicus catalog",), ("product_id", "acquisition_time", "footprint"), "acquisition_time", "product_id", ("EO_LOOKUP", "LIST", "COUNT", "COVERAGE", "OVERVIEW"), True, True),
    "forecast": CatalogEntry("forecast", ("forecast capability catalog", "fact_forecast_artifact"), ("model_id", "run_id", "run_time", "valid_time", "variable_id", "freshness"), "valid_time", "run_id", ("FORECAST", "LIST", "DESCRIBE", "COVERAGE", "OVERVIEW"), True, True),
    "platform": CatalogEntry("platform", ("all registered authoritative layers",), ("coverage", "gaps"), None, None, ("OVERVIEW", "DATASET_PROFILE", "GAP_ANALYSIS", "COVERAGE", "DESCRIBE"), True, True),
    "region": CatalogEntry("region", ("dim_region", "GraphDB LOCATED_IN"), ("region_name",), None, "region_id", ("LIST", "COUNT", "SEARCH", "DESCRIBE", "SPATIAL_LOOKUP"), True, True),
    "document": CatalogEntry("document", ("source_asset", "fact_provenance"), ("title", "url", "checksum", "publication_date"), "publication_date", "source_asset_id", ("LIST", "SEARCH", "DESCRIBE", "PROVENANCE", "COVERAGE"), True, False),
    "hydropower_potential": CatalogEntry(
        "hydropower_potential",
        ("hydropower_potential_engine_v3", "HydroRIVERS_DAG_19408", "Hybrid_Weather_Fusion_v4", "fact_hydropower_potential_assessment"),
        ("annual_gross_energy_gwh", "annual_technical_energy_gwh", "annual_sustainable_energy_gwh", "firm_power_p90_mw", "lcoe_usd_kwh", "live_24h_power_mw", "avoided_co2_kt_per_year"),
        None, "plant_id",
        ("DESCRIBE", "OVERVIEW", "LIST", "RANK", "COMPARE", "FORECAST", "IMPACT_ANALYSIS"),
        True, True,
    ),
}


def public_capabilities() -> dict[str, Any]:
    """Compact capabilities passed to a planner; physical details stay backend-only."""
    return {
        "operations": sorted(OPERATIONS),
        "subjects": sorted(CATALOG),
        "metrics": sorted(METRICS),
        "relations": sorted(RELATIONS),
        "subject_operations": {key: list(value.operations) for key, value in sorted(CATALOG.items())},
        "metric_subjects": {key: list(value.subjects) for key, value in sorted(METRICS.items())},
        "concept_aliases": {key: list(value) for key, value in CONCEPT_ALIASES.items()},
        "metric_aliases": {key: list(value) for key, value in METRIC_ALIASES.items()},
    }


def catalog_manifest() -> dict[str, Any]:
    return {
        "operations": sorted(OPERATIONS),
        "relations": sorted(RELATIONS),
        "metrics": {key: asdict(value) for key, value in METRICS.items()},
        "concepts": {key: asdict(value) for key, value in CATALOG.items()},
        "concept_aliases": {key: list(value) for key, value in CONCEPT_ALIASES.items()},
        "metric_aliases": {key: list(value) for key, value in METRIC_ALIASES.items()},
    }
