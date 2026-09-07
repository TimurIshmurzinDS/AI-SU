from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from backend.graph import ontology


AE = "http://ai-energy.kz/ontology/"
RDFS = "http://www.w3.org/2000/01/rdf-schema#"
XSD = "http://www.w3.org/2001/XMLSchema#"


@dataclass(frozen=True)
class PredicateDefinition:
    concept: str
    uri: str
    datatype_uri: str | None = None
    description: str = ""


class OntologyRegistry:
    """
    Runtime ontology registry.

    Important design rule:

        Claude proposes semantics
                ↓
        SchemaManager reviews concepts
                ↓
        OntologyRegistry exposes ONLY approved concepts
                ↓
        RDF mapping

    This class DOES NOT let the LLM create arbitrary predicates.
    """

    APPROVED_PREDICATES: dict[
        str,
        PredicateDefinition,
    ] = {

        # -------------------------------------------------------------
        # Dataset / provenance-like metadata
        # -------------------------------------------------------------

        "dataLastUpdated": PredicateDefinition(
            concept="dataLastUpdated",
            uri=AE + "dataLastUpdated",
            datatype_uri=XSD + "date",
            description="Date when source record was last researched.",
        ),

        "nameLocal": PredicateDefinition(
            concept="nameLocal",
            uri=AE + "nameLocal",
            datatype_uri=XSD + "string",
            description="Local-language entity name.",
        ),

        "projectNameLocal": PredicateDefinition(
            concept="projectNameLocal",
            uri=AE + "nameLocal",
            datatype_uri=XSD + "string",
            description="Alias of nameLocal.",
        ),

        "alternateNames": PredicateDefinition(
            concept="alternateNames",
            uri=AE + "alternateNames",
            datatype_uri=XSD + "string",
            description="Alternative names for an entity.",
        ),

        # -------------------------------------------------------------
        # Hydropower characteristics
        # -------------------------------------------------------------

        "isBinational": PredicateDefinition(
            concept="isBinational",
            uri=AE + "isBinational",
            datatype_uri=XSD + "boolean",
            description="Whether hydropower project spans two countries.",
        ),

        "capacityInCountry1": PredicateDefinition(
            concept="capacityInCountry1",
            uri=AE + "capacityInCountry1",
            datatype_uri=XSD + "decimal",
            description="Installed capacity allocated to country 1.",
        ),

        "capacityInCountry2": PredicateDefinition(
            concept="capacityInCountry2",
            uri=AE + "capacityInCountry2",
            datatype_uri=XSD + "decimal",
            description="Installed capacity allocated to country 2.",
        ),

        "turbineConfiguration": PredicateDefinition(
            concept="turbineConfiguration",
            uri=AE + "turbineConfiguration",
            datatype_uri=XSD + "string",
            description="Raw/source turbine configuration.",
        ),

        "technologyType": PredicateDefinition(
            concept="technologyType",
            uri=AE + "technologyType",
            datatype_uri=XSD + "string",
            description="Hydropower technology type.",
        ),

        # -------------------------------------------------------------
        # Lifecycle
        # -------------------------------------------------------------

        "operationalStatus": PredicateDefinition(
            concept="operationalStatus",
            uri=AE + "operationalStatus",
            datatype_uri=XSD + "string",
            description="Operational/project status.",
        ),

        "commissioningYear": PredicateDefinition(
            concept="commissioningYear",
            uri=AE + "commissioningYear",
            datatype_uri=XSD + "gYear",
            description="Year the asset entered operation.",
        ),

        "retirementYear": PredicateDefinition(
            concept="retirementYear",
            uri=AE + "retirementYear",
            datatype_uri=XSD + "gYear",
            description="Year the asset was retired.",
        ),

        # -------------------------------------------------------------
        # Organizations
        # -------------------------------------------------------------

        "ownerNameLocal": PredicateDefinition(
            concept="ownerNameLocal",
            uri=AE + "ownerNameLocal",
            datatype_uri=XSD + "string",
            description="Local-language owner name from source.",
        ),

        "operatorNameLocal": PredicateDefinition(
            concept="operatorNameLocal",
            uri=AE + "operatorNameLocal",
            datatype_uri=XSD + "string",
            description="Local-language operator name from source.",
        ),

        # -------------------------------------------------------------
        # Geography / external identifiers
        # -------------------------------------------------------------

        "locationAccuracy": PredicateDefinition(
            concept="locationAccuracy",
            uri=AE + "locationAccuracy",
            datatype_uri=XSD + "string",
            description="Source-provided location accuracy.",
        ),

        "locationIdentifier": PredicateDefinition(
            concept="locationIdentifier",
            uri=AE + "locationIdentifier",
            datatype_uri=XSD + "string",
            description="External location identifier.",
        ),

        "unitIdentifier": PredicateDefinition(
            concept="unitIdentifier",
            uri=AE + "unitIdentifier",
            datatype_uri=XSD + "string",
            description="External unit identifier.",
        ),

        "externalReference": PredicateDefinition(
            concept="externalReference",
            uri=AE + "externalReference",
            datatype_uri=XSD + "anyURI",
            description="External source/reference URL.",
        ),
    }

    # Concepts intentionally NOT automatically approved.
    REVIEW_ONLY = {
        "nearestCity",
        "localArea",
        "majorArea",
        "localAreaCountry2",
        "complexName",
        "locatedNear",
    }

    ALIASES = {
        "projectNameLocal": "nameLocal",
        "commissionYear": "commissioningYear",
        "yearCommissioned": "commissioningYear",
        "retiredYear": "retirementYear",
    }

    def __init__(self):
        self._install_into_legacy_ontology()

    def canonicalize(
        self,
        concept: str,
    ) -> str:
        return self.ALIASES.get(
            concept,
            concept,
        )

    def resolve_predicate(
        self,
        concept: str | None,
    ) -> str | None:

        if not concept:
            return None

        concept = self.canonicalize(
            str(concept)
        )

        definition = (
            self.APPROVED_PREDICATES.get(
                concept
            )
        )

        if definition:
            return definition.uri

        # Fall back to the existing ontology.py mappings.
        return self._lookup_legacy(
            concept
        )

    def resolve_datatype(
        self,
        concept: str | None,
    ) -> str | None:

        if not concept:
            return None

        concept = self.canonicalize(
            str(concept)
        )

        definition = (
            self.APPROVED_PREDICATES.get(
                concept
            )
        )

        if definition:
            return definition.datatype_uri

        return None

    def is_review_only(
        self,
        concept: str,
    ) -> bool:
        return (
            self.canonicalize(concept)
            in self.REVIEW_ONLY
        )

    def approved_concepts(
        self,
    ) -> list[str]:
        return sorted(
            self.APPROVED_PREDICATES
        )

    # -----------------------------------------------------------------
    # Compatibility with current ontology.py
    # -----------------------------------------------------------------

    def _install_into_legacy_ontology(
        self,
    ) -> None:
        """
        Mutate the CURRENT in-process ontology maps so existing code
        continues working without a large rewrite.

        We intentionally detect several possible map names because
        earlier project versions used slightly different constants.
        """

        candidate_names = (
            "PREDICATE_MAP",
            "PREDICATES",
            "PROPERTY_MAP",
            "PROPERTIES",
        )

        found_any = False

        for name in candidate_names:

            mapping = getattr(
                ontology,
                name,
                None,
            )

            if not isinstance(
                mapping,
                dict,
            ):
                continue

            found_any = True

            for concept, definition in (
                self.APPROVED_PREDICATES.items()
            ):
                mapping.setdefault(
                    concept,
                    definition.uri,
                )

            for alias, canonical in (
                self.ALIASES.items()
            ):
                definition = (
                    self.APPROVED_PREDICATES.get(
                        canonical
                    )
                )

                if definition:
                    mapping.setdefault(
                        alias,
                        definition.uri,
                    )

        self.legacy_map_found = (
            found_any
        )

    def _lookup_legacy(
        self,
        concept: str,
    ) -> str | None:

        candidate_names = (
            "PREDICATE_MAP",
            "PREDICATES",
            "PROPERTY_MAP",
            "PROPERTIES",
        )

        for name in candidate_names:

            mapping = getattr(
                ontology,
                name,
                None,
            )

            if not isinstance(
                mapping,
                dict,
            ):
                continue

            value = mapping.get(
                concept
            )

            if isinstance(
                value,
                str,
            ):
                return value

            if isinstance(
                value,
                dict,
            ):
                for key in (
                    "uri",
                    "predicate",
                    "iri",
                ):
                    uri = value.get(
                        key
                    )

                    if isinstance(
                        uri,
                        str,
                    ):
                        return uri

        return None


# Singleton intentionally instantiated at import time.
#
# This gives backward compatibility to components still reading
# the old ontology.py dictionaries.
ontology_registry = OntologyRegistry()
