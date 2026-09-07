from __future__ import annotations

from src.graph import vocab
from src.graph.iris import entity_iri
from src.graph.ntriples import triple


# Only properties useful for semantic exploration/maps are flattened to RDF.
# Complete original source rows remain in CanonicalEntity.metadata and do not
# clutter the human semantic GraphDB layer.
FIELDS = (
    (vocab.LATITUDE, "latitude"),
    (vocab.LONGITUDE, "longitude"),
    (vocab.CAPACITY_MW, "capacity_mw"),
    (vocab.FACILITY_STATUS, "status"),
    (vocab.START_YEAR, "start_year"),
    (vocab.RETIRED_YEAR, "retired_year"),
    (vocab.TECHNOLOGY_NAME, "technology"),
    (vocab.FUEL_NAME, "fuel"),
    (vocab.LOCATION_ACCURACY, "location_accuracy"),
    (vocab.LOCATION_WKT, "wkt"),
    (vocab.GEM_LOCATION_ID, "gem_location_id"),
    (vocab.GEM_UNIT_ID, "gem_unit_id"),
    (vocab.WIKI_URL, "wiki_url"),
    (vocab.CITY_NAME, "city"),
    (vocab.LOCAL_AREA_NAME, "local_area"),
    (vocab.MAJOR_AREA_NAME, "major_area"),
    (vocab.SOURCE_TYPE_NAME, "source_type"),
    (vocab.UNIT_COUNT, "unit_count"),
    (vocab.COORDINATE_CRS, "coordinate_crs"),
)


def project_entity_metadata(triples: set[str], entity) -> None:
    metadata = getattr(entity, "metadata", None) or {}
    subject = entity_iri(entity.entity_id)

    for predicate, key in FIELDS:
        value = metadata.get(key)
        if value is None or str(value).strip() == "":
            continue
        triples.add(
            triple(
                subject,
                predicate,
                str(value),
                object_is_iri=False,
            )
        )

# V14.5P KZ HYDRO REGISTRY METADATA
FIELDS = FIELDS + (
    (vocab.BIN, "bin"),
    (vocab.BIN, "registry_bin"),
    (vocab.PHONE, "phone"),
    (vocab.EMAIL, "email"),
    (
        vocab.ADMINISTRATIVE_ADDRESS,
        "administrative_address",
    ),
    (
        vocab.POSTAL_ADDRESS,
        "postal_address",
    ),
    (vocab.DISTRICT_NAME, "district"),
    (vocab.HYDROPOWER_TYPE, "hydropower_type"),
    (
        vocab.COMMISSIONING_YEAR,
        "commissioning_year",
    ),
)
