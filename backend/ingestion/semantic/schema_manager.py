from __future__ import annotations

import re
from collections import Counter
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


AE = "http://ai-energy.kz/ontology/"

RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
RDFS = "http://www.w3.org/2000/01/rdf-schema#"
XSD = "http://www.w3.org/2001/XMLSchema#"


class SchemaDecision(str, Enum):
    REUSE = "reuse"
    ALIAS = "alias"
    CREATE = "create"
    REVIEW = "review"
    REJECT = "reject"


class SchemaConceptProposal(BaseModel):
    source_concept: str

    canonical_concept: str

    decision: SchemaDecision

    uri: str | None = None

    role: str | None = None

    knowledge_kind: str | None = None

    source_columns: list[str] = Field(
        default_factory=list
    )

    confidence: float = 0.0

    reason: str = ""


class OntologyChangeProposal(BaseModel):
    concepts: list[SchemaConceptProposal] = Field(
        default_factory=list
    )

    reuse_count: int = 0
    alias_count: int = 0
    create_count: int = 0
    review_count: int = 0
    reject_count: int = 0

    warnings: list[str] = Field(
        default_factory=list
    )


class SchemaManager:
    """
    Safe ontology/schema gate.

    Important:

    - Claude may propose semantic concepts.
    - Claude does NOT directly create RDF predicates.
    - SchemaManager decides what can be reused,
      canonicalized, proposed, reviewed, or rejected.
    - v1 does not mutate GraphDB or ontology.py.
    """

    # -----------------------------------------------------------------
    # Existing application ontology
    # -----------------------------------------------------------------

    KNOWN_PREDICATES = {
        # Existing original ontology
        "value",
        "unit",
        "observedAt",
        "generatedBy",
        "confidence",
        "severity",
        "anomalyType",
        "forecastHorizon",
        "modelVersion",

        # Added for energy/water
        "installedCapacity",
        "turbineCount",
        "locatedOnRiver",
        "locatedIn",
        "ownedBy",
        "operatedBy",
        "connectedTo",
        "suppliedBy",

        # Temporal state
        "stateOf",
        "stateProperty",
        "stateValue",
        "validAt",
    }

    KNOWN_CLASSES = {
        "Sensor",
        "Measurement",
        "Observation",
        "Forecast",
        "AnomalyEvent",
        "MLModel",
        "DomainAsset",
        "HydroFeature",
        "HydropowerPlant",
        "PowerPlant",
        "Reservoir",
        "Dam",
        "Substation",
        "IndustrialFacility",
        "Organization",
        "AdministrativeRegion",
        "TemporalState",
    }

    # -----------------------------------------------------------------
    # Canonical aliases
    # -----------------------------------------------------------------

    ALIASES = {
        # Names
        "projectName": "name",
        "projectNameLocal": "nameLocal",

        # Energy
        "capacity": "installedCapacity",
        "capacityMW": "installedCapacity",
        "installedPower": "installedCapacity",
        "installedPowerMW": "installedCapacity",

        "numberOfTurbines": "turbineCount",
        "turbinesCount": "turbineCount",

        # Geography
        "river": "locatedOnRiver",
        "watercourse": "locatedOnRiver",

        "country": "locatedIn",
        "province": "locatedIn",
        "region": "locatedIn",

        # Organization
        "ownerOrganization": "ownedBy",
        "operatorOrganization": "operatedBy",

        # Lifecycle
        "commissionYear": "commissioningYear",
        "yearCommissioned": "commissioningYear",
        "retiredYear": "retirementYear",
    }

    # -----------------------------------------------------------------
    # Concepts that are reasonable ontology extensions
    # -----------------------------------------------------------------

    SAFE_EXTENSION_CONCEPTS = {
        "dataLastUpdated",
        "name",
        "nameLocal",
        "alternateNames",

        "isBinational",
        "capacityInCountry1",
        "capacityInCountry2",

        "turbineConfiguration",

        "operationalStatus",
        "commissioningYear",
        "retirementYear",

        "technologyType",

        "ownerNameLocal",
        "operatorNameLocal",

        "locationAccuracy",

        "locationIdentifier",
        "unitIdentifier",
        "externalReference",

        "latitude",
        "longitude",
    }

    # -----------------------------------------------------------------
    # Concepts that need more semantic modeling before creation
    # -----------------------------------------------------------------

    REVIEW_CONCEPTS = {
        "nearestCity",
        "localArea",
        "majorArea",
        "localAreaCountry2",
        "complexName",
    }

    def audit_profile(
        self,
        profile: Any,
    ) -> OntologyChangeProposal:

        proposals: dict[
            str,
            SchemaConceptProposal,
        ] = {}

        columns = getattr(
            profile,
            "columns",
            [],
        )

        for column in columns:

            source_column = str(
                getattr(
                    column,
                    "column",
                    "",
                )
                or ""
            ).strip()

            concept = getattr(
                column,
                "concept",
                None,
            )

            predicate = getattr(
                column,
                "predicate",
                None,
            )

            role = self._enum_value(
                getattr(
                    column,
                    "role",
                    None,
                )
            )

            knowledge_kind = self._enum_value(
                getattr(
                    column,
                    "knowledge_kind",
                    None,
                )
            )

            confidence = float(
                getattr(
                    column,
                    "confidence",
                    0.0,
                )
                or 0.0
            )

            # ---------------------------------------------------------
            # Relations primarily use predicate rather than concept.
            # ---------------------------------------------------------

            semantic_name = (
                predicate
                if predicate
                else concept
            )

            if not semantic_name:
                continue

            semantic_name = str(
                semantic_name
            ).strip()

            if not semantic_name:
                continue

            decision = self.classify(
                concept=semantic_name,
                role=role,
                knowledge_kind=knowledge_kind,
                confidence=confidence,
            )

            key = (
                decision.canonical_concept
            )

            existing = proposals.get(
                key
            )

            if existing is None:

                decision.source_columns = [
                    source_column
                ]

                proposals[
                    key
                ] = decision

            else:

                if (
                    source_column
                    and source_column
                    not in existing.source_columns
                ):
                    existing.source_columns.append(
                        source_column
                    )

                existing.confidence = max(
                    existing.confidence,
                    confidence,
                )

        result = OntologyChangeProposal(
            concepts=list(
                proposals.values()
            )
        )

        counter = Counter(
            item.decision.value
            for item in result.concepts
        )

        result.reuse_count = counter[
            SchemaDecision.REUSE.value
        ]

        result.alias_count = counter[
            SchemaDecision.ALIAS.value
        ]

        result.create_count = counter[
            SchemaDecision.CREATE.value
        ]

        result.review_count = counter[
            SchemaDecision.REVIEW.value
        ]

        result.reject_count = counter[
            SchemaDecision.REJECT.value
        ]

        return result

    def classify(
        self,
        *,
        concept: str,
        role: str | None,
        knowledge_kind: str | None,
        confidence: float,
    ) -> SchemaConceptProposal:

        original = concept

        canonical = self.ALIASES.get(
            original,
            original,
        )

        # -------------------------------------------------------------
        # Already known
        # -------------------------------------------------------------

        if canonical in self.KNOWN_PREDICATES:

            decision = (
                SchemaDecision.ALIAS
                if canonical != original
                else SchemaDecision.REUSE
            )

            return SchemaConceptProposal(
                source_concept=original,
                canonical_concept=canonical,
                decision=decision,
                uri=AE + canonical,
                role=role,
                knowledge_kind=knowledge_kind,
                confidence=confidence,
                reason=(
                    "Mapped to existing ontology predicate."
                ),
            )

        # -------------------------------------------------------------
        # Explicit review list
        # -------------------------------------------------------------

        if canonical in self.REVIEW_CONCEPTS:

            return SchemaConceptProposal(
                source_concept=original,
                canonical_concept=canonical,
                decision=SchemaDecision.REVIEW,
                uri=None,
                role=role,
                knowledge_kind=knowledge_kind,
                confidence=confidence,
                reason=(
                    "Concept likely requires richer "
                    "entity/relation modeling."
                ),
            )

        # -------------------------------------------------------------
        # Known safe extensions
        # -------------------------------------------------------------

        if canonical in self.SAFE_EXTENSION_CONCEPTS:

            return SchemaConceptProposal(
                source_concept=original,
                canonical_concept=canonical,
                decision=SchemaDecision.CREATE,
                uri=AE + canonical,
                role=role,
                knowledge_kind=knowledge_kind,
                confidence=confidence,
                reason=(
                    "Domain concept is suitable for "
                    "ontology extension proposal."
                ),
            )

        # -------------------------------------------------------------
        # Unknown but syntactically sane high-confidence semantic concept
        # -------------------------------------------------------------

        if (
            self._safe_identifier(
                canonical
            )
            and confidence >= 0.85
            and role in {
                "attribute",
                "identifier",
                "text",
                "time",
                "relation",
            }
        ):

            return SchemaConceptProposal(
                source_concept=original,
                canonical_concept=canonical,
                decision=SchemaDecision.REVIEW,
                uri=None,
                role=role,
                knowledge_kind=knowledge_kind,
                confidence=confidence,
                reason=(
                    "High-confidence concept, but not "
                    "yet approved by ontology policy."
                ),
            )

        # -------------------------------------------------------------
        # Everything else
        # -------------------------------------------------------------

        return SchemaConceptProposal(
            source_concept=original,
            canonical_concept=canonical,
            decision=SchemaDecision.REVIEW,
            uri=None,
            role=role,
            knowledge_kind=knowledge_kind,
            confidence=confidence,
            reason=(
                "Unknown or ambiguous concept."
            ),
        )

    @staticmethod
    def _safe_identifier(
        value: str,
    ) -> bool:
        return bool(
            re.fullmatch(
                r"[A-Za-z][A-Za-z0-9_]{1,80}",
                value,
            )
        )

    @staticmethod
    def _enum_value(
        value: Any,
    ) -> str | None:

        if value is None:
            return None

        enum_value = getattr(
            value,
            "value",
            None,
        )

        if enum_value is not None:
            return str(
                enum_value
            )

        return str(
            value
        )


def print_schema_audit(
    audit: OntologyChangeProposal,
) -> None:

    print()
    print("=" * 100)
    print("SCHEMA MANAGER")
    print("=" * 100)

    print(
        "Unique semantic concepts:",
        len(audit.concepts),
    )

    print(
        "Reuse:",
        audit.reuse_count,
    )

    print(
        "Aliases:",
        audit.alias_count,
    )

    print(
        "Create proposals:",
        audit.create_count,
    )

    print(
        "Review:",
        audit.review_count,
    )

    print(
        "Reject:",
        audit.reject_count,
    )

    groups = [
        SchemaDecision.REUSE,
        SchemaDecision.ALIAS,
        SchemaDecision.CREATE,
        SchemaDecision.REVIEW,
        SchemaDecision.REJECT,
    ]

    for group in groups:

        items = [
            item
            for item in audit.concepts
            if item.decision == group
        ]

        if not items:
            continue

        print()
        print(
            group.value.upper()
        )

        for item in items:

            columns = ", ".join(
                item.source_columns
            )

            print(
                "  ",
                item.source_concept,
                "=>",
                item.canonical_concept,
                "| role=",
                item.role,
                "| confidence=",
                round(
                    item.confidence,
                    3,
                ),
            )

            if columns:
                print(
                    "      columns:",
                    columns,
                )

            print(
                "      reason:",
                item.reason,
            )
