from __future__ import annotations

BASE = "https://aiforenergy.kz/ontology/"
ID_BASE = "https://aiforenergy.kz/id/"

RDF = (
    "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
)
RDFS = (
    "http://www.w3.org/2000/01/rdf-schema#"
)
SKOS = (
    "http://www.w3.org/2004/02/skos/core#"
)
PROV = (
    "http://www.w3.org/ns/prov#"
)
XSD = (
    "http://www.w3.org/2001/XMLSchema#"
)

TYPE = RDF + "type"
LABEL = RDFS + "label"
ALT_LABEL = SKOS + "altLabel"

CANONICAL_ENTITY = BASE + "CanonicalEntity"
CANONICAL_RELATION = BASE + "CanonicalRelation"
CANONICAL_ASSERTION = BASE + "CanonicalAssertion"
SOURCE_ASSET = BASE + "SourceAsset"
EVIDENCE_REF = BASE + "EvidenceReference"

ENTITY_ID = BASE + "entityId"
ENTITY_TYPE = BASE + "entityType"
REGION_NAME = BASE + "regionName"
OBSERVATION_COUNT = BASE + "observationCount"
FIRST_OBSERVATION_DATE = BASE + "firstObservationDate"
LAST_OBSERVATION_DATE = BASE + "lastObservationDate"
UNIT_LABEL = BASE + "unitLabel"
DOMAIN_NAME = BASE + "domainName"
PARAMETER_CODE = BASE + "parameterCode"
ENTITY_STATUS = BASE + "entityStatus"

RELATION_ID = BASE + "relationId"
RELATION_STATUS = BASE + "relationStatus"
RELATION_SUBJECT = BASE + "relationSubject"
RELATION_PREDICATE = BASE + "relationPredicate"
RELATION_OBJECT = BASE + "relationObject"

ASSERTION_ID = BASE + "assertionId"
SUPPORTS_RELATION = BASE + "supportsRelation"
CONFIDENCE = BASE + "confidence"
EXTRACTION_METHOD = BASE + "extractionMethod"
SOURCE_TEXT = BASE + "sourceText"
SOURCE_NAME = BASE + "sourceName"
ASSET_ID = BASE + "assetId"
EVIDENCE_ID = BASE + "evidenceId"
HAS_EVIDENCE = BASE + "hasEvidence"
METADATA_JSON = BASE + "metadataJson"

# V14_5R_REGISTRY_METRICS
EMPLOYEE_COUNT = BASE + "employeeCount"
FEMALE_EMPLOYEE_COUNT = BASE + "femaleEmployeeCount"
MALE_EMPLOYEE_COUNT = BASE + "maleEmployeeCount"
JOB_COUNT = BASE + "jobCount"
FEMALE_JOB_COUNT = BASE + "femaleJobCount"
MALE_JOB_COUNT = BASE + "maleJobCount"

WAS_DERIVED_FROM = PROV + "wasDerivedFrom"

ENTITY_CLASS_BY_TYPE = {
    "hydrological_station":
        BASE + "HydrologicalStation",
    "meteorological_station":
        BASE + "MeteorologicalStation",
    "river":
        BASE + "River",
    "lake":
        BASE + "Lake",
    "reservoir":
        BASE + "Reservoir",
    "settlement":
        BASE + "Settlement",
    "region":
        BASE + "Region",
    "country":
        BASE + "Country",
    "parameter":
        BASE + "Parameter",
    "observation_summary":
        BASE + "ObservationSummary",
    "hydropower_plant":
        BASE + "HydropowerPlant",
    "organization":
        BASE + "Organization",
    "electricity_system":
        BASE + "ElectricitySystem",
}

PREDICATE_BY_NAME = {
    "DESCRIBES":
        BASE + "describes",
    "HAS_REGIONAL_METRIC":
        BASE + "hasRegionalMetric",
    "OBSERVES":
        BASE + "observes",
    "LOCATED_AT":
        BASE + "locatedAt",
    "LOCATED_IN":
        BASE + "locatedIn",
    "LOCATED_ON":
        BASE + "locatedOn",
    "OPERATED_BY":
        BASE + "operatedBy",
    "OWNED_BY":
        BASE + "ownedBy",
    "PART_OF":
        BASE + "partOf",
    "FEEDS":
        BASE + "feeds",
    "CONNECTED_TO":
        BASE + "connectedTo",
    "USES_RESERVOIR":
        BASE + "usesReservoir",
    "HAS_OBSERVATION_SUMMARY":
        BASE + "hasObservationSummary",
    "FOR_PARAMETER":
        BASE + "forParameter",
}

# V14.5J DATAINFOPARSE GEO VOCAB
WGS84 = "http://www.w3.org/2003/01/geo/wgs84_pos#"

LATITUDE = WGS84 + "lat"
LONGITUDE = WGS84 + "long"

CAPACITY_MW = BASE + "capacityMW"
FACILITY_STATUS = BASE + "facilityStatus"
START_YEAR = BASE + "startYear"
RETIRED_YEAR = BASE + "retiredYear"
TECHNOLOGY_NAME = BASE + "technologyName"
FUEL_NAME = BASE + "fuelName"
LOCATION_ACCURACY = BASE + "locationAccuracy"
LOCATION_WKT = BASE + "locationWKT"
GEM_LOCATION_ID = BASE + "gemLocationId"
GEM_UNIT_ID = BASE + "gemUnitId"
WIKI_URL = BASE + "wikiUrl"
CITY_NAME = BASE + "cityName"
LOCAL_AREA_NAME = BASE + "localAreaName"
MAJOR_AREA_NAME = BASE + "majorAreaName"
SOURCE_TYPE_NAME = BASE + "sourceTypeName"
UNIT_COUNT = BASE + "unitCount"
COORDINATE_CRS = BASE + "coordinateCRS"

ENTITY_CLASS_BY_TYPE.update({
    "country": BASE + "Country",
    "solar_power_plant": BASE + "SolarPowerPlant",
    "wind_power_plant": BASE + "WindPowerPlant",
    "coal_power_plant": BASE + "CoalPowerPlant",
    "oil_gas_power_plant": BASE + "OilGasPowerPlant",
    "nuclear_power_plant": BASE + "NuclearPowerPlant",
    "energy_unit": BASE + "EnergyUnit",
})

PREDICATE_BY_NAME.update({
    "LOCATED_IN": BASE + "locatedIn",
    "LOCATED_ON": BASE + "locatedOn",
    "PART_OF": BASE + "partOf",
    "OWNED_BY": BASE + "ownedBy",
    "OPERATED_BY": BASE + "operatedBy",
})

# V14.5P KZ HYDRO REGISTRY VOCAB
BIN = BASE + "bin"
PHONE = BASE + "phone"
EMAIL = BASE + "email"
ADMINISTRATIVE_ADDRESS = BASE + "administrativeAddress"
POSTAL_ADDRESS = BASE + "postalAddress"
DISTRICT_NAME = BASE + "districtName"
HYDROPOWER_TYPE = BASE + "hydropowerType"
COMMISSIONING_YEAR = BASE + "commissioningYear"

PREDICATE_BY_NAME.update({
    "REGISTERED_TO": BASE + "registeredTo",
})

# V14.5Q ILI-BALKHASH HYDROGRAPHY VOCAB
FLOWS_INTO = BASE + "flowsInto"
TRIBUTARY_OF = BASE + "tributaryOf"
DRAINS_TO = BASE + "drainsTo"

PREDICATE_BY_NAME.update({
    "FLOWS_INTO": FLOWS_INTO,
    "TRIBUTARY_OF": TRIBUTARY_OF,
    "DRAINS_TO": DRAINS_TO,
})

# Kazakhstan national hydrography and water-management topology.
WATER_MANAGEMENT_BASIN = BASE + "WaterManagementBasin"
RIVER_REACH = BASE + "RiverReach"
CATCHMENT = BASE + "Catchment"

WITHIN_BASIN = BASE + "withinBasin"
UPSTREAM_OF = BASE + "upstreamOf"
DOWNSTREAM_OF = BASE + "downstreamOf"
MONITORS = BASE + "monitors"
INFLOW_TO = BASE + "inflowTo"
OUTFLOW_FROM = BASE + "outflowFrom"

EVIDENCE_TYPE = BASE + "evidenceType"
EVIDENCE_METHOD = BASE + "evidenceMethod"
SOURCE_CHECKSUM = BASE + "sourceChecksum"
SOURCE_VERSION = BASE + "sourceVersion"
VALID_FROM = BASE + "validFrom"
VALID_TO = BASE + "validTo"

ENTITY_CLASS_BY_TYPE.update({
    "water_management_basin": WATER_MANAGEMENT_BASIN,
    "river_reach": RIVER_REACH,
    "catchment": CATCHMENT,
})

PREDICATE_BY_NAME.update({
    "WITHIN_BASIN": WITHIN_BASIN,
    "UPSTREAM_OF": UPSTREAM_OF,
    "DOWNSTREAM_OF": DOWNSTREAM_OF,
    "MONITORS": MONITORS,
    "INFLOW_TO": INFLOW_TO,
    "OUTFLOW_FROM": OUTFLOW_FROM,
})
