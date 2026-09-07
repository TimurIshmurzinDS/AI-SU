from backend.graph.ontology_registry import (
    ontology_registry,
)


def main():

    print()
    print("=" * 80)
    print("ONTOLOGY REGISTRY TEST")
    print("=" * 80)

    required = {
        "isBinational",
        "capacityInCountry1",
        "capacityInCountry2",
        "turbineConfiguration",
        "operationalStatus",
        "commissioningYear",
        "retirementYear",
        "technologyType",
        "locationAccuracy",
    }

    for concept in sorted(required):

        uri = (
            ontology_registry
            .resolve_predicate(
                concept
            )
        )

        datatype = (
            ontology_registry
            .resolve_datatype(
                concept
            )
        )

        print(
            concept,
            "=>",
            uri,
            "| datatype=",
            datatype,
        )

        assert uri is not None, (
            f"Predicate unresolved: {concept}"
        )

    print()
    print(
        "Review-only locatedNear:",
        ontology_registry
        .is_review_only(
            "locatedNear"
        ),
    )

    assert (
        ontology_registry
        .is_review_only(
            "locatedNear"
        )
        is True
    )

    print()
    print("SUCCESS")


if __name__ == "__main__":
    main()
