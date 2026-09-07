from __future__ import annotations


# ============================================================
# Namespaces
# ============================================================

RDF = (
    "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
)

RDFS = (
    "http://www.w3.org/2000/01/rdf-schema#"
)

XSD = (
    "http://www.w3.org/2001/XMLSchema#"
)

SOSA = (
    "http://www.w3.org/ns/sosa/"
)

HYF = (
    "http://www.opengis.net/ont/hy_features#"
)

AE = (
    "http://ai-energy.kz/ontology/"
)

AE_RESOURCE = (
    "http://ai-energy.kz/resource/"
)


# ============================================================
# Classes
# ============================================================

CLASS_MAP = {
    "Sensor":
        SOSA + "Sensor",

    "Measurement":
        SOSA + "Observation",

    "Observation":
        SOSA + "Observation",

    "Forecast":
        AE + "Forecast",

    "AnomalyEvent":
        AE + "AnomalyEvent",

    "MLModel":
        AE + "MLModel",

    "DomainAsset":
        AE + "DomainAsset",

    "HydroFeature":
        HYF + "HY_HydroFeature",

    "HydropowerPlant":
        AE + "HydropowerPlant",

    "PowerPlant":
        AE + "PowerPlant",

    "Reservoir":
        AE + "Reservoir",

    "Dam":
        AE + "Dam",

    "Substation":
        AE + "Substation",

    "IndustrialFacility":
        AE + "IndustrialFacility",

    "Organization":
        AE + "Organization",

    "AdministrativeRegion":
        AE + "AdministrativeRegion",

    # Temporal knowledge
    "TemporalState":
        AE + "TemporalState",
}


# ============================================================
# Predicates
# ============================================================

PREDICATE_MAP = {
    # SOSA
    "madeBySensor":
        SOSA + "madeBySensor",

    "hasFeatureOfInterest":
        SOSA + "hasFeatureOfInterest",

    "timestamp":
        SOSA + "resultTime",

    "value":
        SOSA + "hasSimpleResult",

    # Existing AE
    "metric":
        AE + "metric",

    "unit":
        AE + "unit",

    "observesAsset":
        AE + "observesAsset",

    "generatedBy":
        AE + "generatedBy",

    "predictsFor":
        AE + "predictsFor",

    "detectedFor":
        AE + "detectedFor",

    "forecastFor":
        AE + "forecastFor",

    "generatedAt":
        AE + "generatedAt",

    "lowerBound":
        AE + "lowerBound",

    "upperBound":
        AE + "upperBound",

    "anomalyScore":
        AE + "anomalyScore",

    "isAnomaly":
        AE + "isAnomaly",

    "observedValue":
        AE + "observedValue",

    "modelVersion":
        AE + "modelVersion",

    "externalId":
        AE + "externalId",

    # Hydropower
    "installedCapacity":
        AE + "installedCapacity",

    "turbineCount":
        AE + "turbineCount",

    "locatedOnRiver":
        AE + "locatedOnRiver",

    "locatedIn":
        AE + "locatedIn",

    "ownedBy":
        AE + "ownedBy",

    "operatedBy":
        AE + "operatedBy",

    "connectedTo":
        AE + "connectedTo",

    "suppliedBy":
        AE + "suppliedBy",

    # Temporal state model
    "stateOf":
        AE + "stateOf",

    "stateProperty":
        AE + "stateProperty",

    "stateValue":
        AE + "stateValue",

    "validAt":
        AE + "validAt",
}


def class_uri(
    entity_type: str,
) -> str | None:
    return CLASS_MAP.get(
        entity_type
    )


def predicate_uri(
    predicate: str,
) -> str | None:
    return PREDICATE_MAP.get(
        predicate
    )


def is_known_class(
    entity_type: str,
) -> bool:
    return entity_type in CLASS_MAP


def is_known_predicate(
    predicate: str,
) -> bool:
    return predicate in PREDICATE_MAP
