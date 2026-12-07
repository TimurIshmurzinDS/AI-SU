"""Small OWL/RDFS TBox for the operational hydro knowledge graph."""

from src.graph import vocab
from src.graph.ntriples import triple


RDFS_SUBCLASS = vocab.RDFS + "subClassOf"
RDFS_DOMAIN = vocab.RDFS + "domain"
RDFS_RANGE = vocab.RDFS + "range"
OWL = "http://www.w3.org/2002/07/owl#"
OWL_CLASS = OWL + "Class"
OWL_OBJECT_PROPERTY = OWL + "ObjectProperty"
OWL_INVERSE_OF = OWL + "inverseOf"

HYDROLOGICAL_FEATURE = vocab.BASE + "HydrologicalFeature"
WATER_BODY = vocab.BASE + "WaterBody"
ENERGY_ASSET = vocab.BASE + "EnergyAsset"
ADMINISTRATIVE_AREA = vocab.BASE + "AdministrativeArea"
MONITORING_STATION = vocab.BASE + "MonitoringStation"
HAS_ASSET = vocab.BASE + "hasAsset"
HAS_TRIBUTARY = vocab.BASE + "hasTributary"


def ontology_triples() -> set[str]:
    result: set[str] = set()
    classes = {
        HYDROLOGICAL_FEATURE,
        WATER_BODY,
        ENERGY_ASSET,
        ADMINISTRATIVE_AREA,
        MONITORING_STATION,
        *vocab.ENTITY_CLASS_BY_TYPE.values(),
    }
    for class_iri in classes:
        result.add(triple(class_iri, vocab.TYPE, OWL_CLASS))

    subclass_pairs = (
        (vocab.BASE + "River", WATER_BODY),
        (vocab.BASE + "Lake", WATER_BODY),
        (vocab.BASE + "Reservoir", WATER_BODY),
        (vocab.RIVER_REACH, vocab.BASE + "River"),
        (vocab.CATCHMENT, HYDROLOGICAL_FEATURE),
        (vocab.WATER_MANAGEMENT_BASIN, HYDROLOGICAL_FEATURE),
        (WATER_BODY, HYDROLOGICAL_FEATURE),
        (vocab.BASE + "HydrologicalStation", vocab.BASE + "CanonicalEntity"),
        (MONITORING_STATION, vocab.CANONICAL_ENTITY),
        (vocab.BASE + "HydrologicalStation", MONITORING_STATION),
        (vocab.BASE + "MeteorologicalStation", MONITORING_STATION),
        (vocab.BASE + "HydropowerPlant", ENERGY_ASSET),
        (vocab.BASE + "Country", ADMINISTRATIVE_AREA),
        (vocab.BASE + "Region", ADMINISTRATIVE_AREA),
    )
    for child, parent in subclass_pairs:
        result.add(triple(child, RDFS_SUBCLASS, parent))

    # Class resources need readable labels in the explorer just like ABox
    # entities.  Predicate resources remain schema-only and are never data
    # nodes in the main visualization.
    for class_iri in classes:
        result.add(
            triple(
                class_iri,
                vocab.LABEL,
                class_iri.removeprefix(vocab.BASE),
                object_is_iri=False,
            )
        )

    properties = {
        **vocab.PREDICATE_BY_NAME,
        "HAS_ASSET": HAS_ASSET,
        "HAS_TRIBUTARY": HAS_TRIBUTARY,
    }
    for property_iri in set(properties.values()):
        result.add(triple(property_iri, vocab.TYPE, OWL_OBJECT_PROPERTY))

    domains_and_ranges = (
        (vocab.FLOWS_INTO, HYDROLOGICAL_FEATURE, HYDROLOGICAL_FEATURE),
        (vocab.TRIBUTARY_OF, vocab.BASE + "River", vocab.BASE + "River"),
        (vocab.BASE + "usesReservoir", vocab.BASE + "HydropowerPlant", vocab.BASE + "Reservoir"),
        (vocab.BASE + "ownedBy", ENERGY_ASSET, vocab.BASE + "Organization"),
        (vocab.BASE + "operatedBy", ENERGY_ASSET, vocab.BASE + "Organization"),
        (vocab.BASE + "locatedIn", vocab.BASE + "CanonicalEntity", ADMINISTRATIVE_AREA),
        (vocab.BASE + "locatedOn", vocab.BASE + "CanonicalEntity", HYDROLOGICAL_FEATURE),
        (vocab.BASE + "registeredTo", vocab.BASE + "HydropowerPlant", vocab.BASE + "Organization"),
        (vocab.BASE + "observes", MONITORING_STATION, vocab.BASE + "Parameter"),
        (vocab.WITHIN_BASIN, HYDROLOGICAL_FEATURE, vocab.WATER_MANAGEMENT_BASIN),
        (vocab.UPSTREAM_OF, vocab.RIVER_REACH, vocab.RIVER_REACH),
        (vocab.DOWNSTREAM_OF, vocab.RIVER_REACH, vocab.RIVER_REACH),
        (vocab.MONITORS, vocab.BASE + "HydrologicalStation", HYDROLOGICAL_FEATURE),
        (vocab.INFLOW_TO, HYDROLOGICAL_FEATURE, HYDROLOGICAL_FEATURE),
        (vocab.OUTFLOW_FROM, HYDROLOGICAL_FEATURE, HYDROLOGICAL_FEATURE),
    )
    for property_iri, domain, range_ in domains_and_ranges:
        result.add(triple(property_iri, RDFS_DOMAIN, domain))
        result.add(triple(property_iri, RDFS_RANGE, range_))

    result.add(triple(vocab.TRIBUTARY_OF, OWL_INVERSE_OF, HAS_TRIBUTARY))
    result.add(triple(vocab.BASE + "ownedBy", OWL_INVERSE_OF, HAS_ASSET))
    result.add(triple(vocab.UPSTREAM_OF, OWL_INVERSE_OF, vocab.DOWNSTREAM_OF))
    result.add(triple(vocab.INFLOW_TO, OWL_INVERSE_OF, vocab.OUTFLOW_FROM))
    return result
