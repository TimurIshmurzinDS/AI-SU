from __future__ import annotations

import argparse
import json
import uuid
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from src.canonical.entity_registry import EntityRegistry
from src.canonical.relations import (
    CanonicalAssertion,
    CanonicalRelation,
)
from src.semantics.ids import relation_id
from src.semantics.store import SemanticStore


SOURCE_NAME = "ili-balkhash-hydrography-v14.5q"

ASSERTION_NAMESPACE = uuid.UUID(
    "7ee7b7ff-215e-4fb8-a73d-81b4f06d0cb9"
)


SOURCES = {
    "balkhash_feeders_research": {
        "url": (
            "https://www.sciencedirect.com/science/article/"
            "pii/S0959652620316619"
        ),
        "title": (
            "Sustainable water management for cross-border resources: "
            "The Balkhash Lake Basin of Central Asia, 1931–2015"
        ),
        "supports": (
            "Lake Balkhash is connected to the Ili, Karatal, "
            "Aksu, Lepsy and Ayaguz rivers."
        ),
    },
    "ili_tributaries_mdpi": {
        "url": (
            "https://www.mdpi.com/2076-3417/15/20/10872"
        ),
        "title": (
            "Monitoring of Polychlorinated Biphenyls in the "
            "Transboundary Ile River and Characteristics of Its "
            "Transformations Along the River’s Discharge"
        ),
        "supports": (
            "Within Kazakhstan the Ili receives Charyn, Shelek, "
            "Turgen, Issyk, Talgar, Kaskelen and Kurty from the left; "
            "Khorgos, Usek and Borokhudzir are major right-bank "
            "tributaries."
        ),
    },
    "karatal_koksu": {
        "url": (
            "https://en.wikipedia.org/wiki/Karatal"
        ),
        "title": "Karatal",
        "supports": (
            "Koksu flows into the Karatal; Karatal flows into "
            "Lake Balkhash."
        ),
    },
    "shelek_bartogay": {
        "url": (
            "https://en.wikipedia.org/wiki/Chilik_(river)"
        ),
        "title": "Chilik (Shelek) River",
        "supports": (
            "Shelek is a tributary of the Ili; Bartogay reservoir "
            "is on the Shelek."
        ),
    },
    "talgar_kapshagay": {
        "url": (
            "https://en.wikipedia.org/wiki/Talgar_(river)"
        ),
        "title": "Talgar River",
        "supports": (
            "Since 1970 the Talgar has its mouth in the "
            "Kapshagay Reservoir."
        ),
    },
    "kapshagay_official": {
        "url": (
            "https://www.gov.kz/memleket/entities/water/press/"
            "news/details/1215893?lang=ru"
        ),
        "title": (
            "Ministry of Water Resources: Kapshagay Reservoir"
        ),
        "supports": (
            "Kapshagay Reservoir regulates the transboundary Ili "
            "River, which flows into Lake Balkhash."
        ),
    },
    "moynak_official": {
        "url": (
            "https://samruk-energy.kz/en/company/group-of-companies/"
            "ao-mojnakskaya-gidroelektrostantsiya-imeni-u-d-kantaeva"
        ),
        "title": "Samruk-Energy: Moynak HPP",
        "supports": (
            "Moynak HPP complex includes the regulated Bestubinsk "
            "Reservoir and is located on the upper Charyn River."
        ),
    },
    "samruk_water_sources": {
        "url": (
            "https://ar2019.samruk-energy.kz/en/ecology_category.php"
        ),
        "title": "Samruk-Energy annual report: water sources",
        "supports": (
            "Moynak HPP uses the Charyn River and Bestyubinsk "
            "Reservoir; Kapshagay HPP uses Kapshagay Reservoir."
        ),
    },
    "altyn_emel_waters": {
        "url": (
            "https://altynemel.kz/index.php/en/about-the-park/"
            "landscape/waters"
        ),
        "title": "Altyn-Emel National Park: Waters",
        "supports": (
            "The regional hydrographic network includes Khorgos, "
            "Usek, Borokhudzir, Sharyn, Karkara, Shelek, Turgen, "
            "Issyk, Talgar, Kaskelen, Baskan and Sarkand."
        ),
    },
}


@dataclass(frozen=True)
class EntitySeed:
    name: str
    entity_type: str
    region: str | None
    aliases: tuple[str, ...] = ()
    source_keys: tuple[str, ...] = ()


ENTITY_SEEDS = (
    EntitySeed(
        "Lake Balkhash",
        "lake",
        None,
        (
            "Balkhash",
            "Балхаш",
            "Балқаш",
            "Lake Balqash",
        ),
        (
            "balkhash_feeders_research",
            "kapshagay_official",
        ),
    ),
    EntitySeed(
        "Ili River",
        "river",
        "Almaty Region",
        (
            "Ili",
            "Ile River",
            "Іле",
            "Или",
        ),
        (
            "balkhash_feeders_research",
            "ili_tributaries_mdpi",
        ),
    ),
    EntitySeed(
        "Karatal River",
        "river",
        "Jetisu Region",
        (
            "Karatal",
            "Қаратал",
            "Каратал",
        ),
        (
            "balkhash_feeders_research",
            "karatal_koksu",
        ),
    ),
    EntitySeed(
        "Aksu River",
        "river",
        "Jetisu Region",
        (
            "Aksu",
            "Ақсу",
            "Аксу",
        ),
        (
            "balkhash_feeders_research",
        ),
    ),
    EntitySeed(
        "Lepsy River",
        "river",
        "Jetisu Region",
        (
            "Lepsy",
            "Lepsa",
            "Lepse",
            "Лепсы",
            "Лепсі",
        ),
        (
            "balkhash_feeders_research",
        ),
    ),
    EntitySeed(
        "Koksu River",
        "river",
        "Jetisu Region",
        (
            "Koksu",
            "Коксу",
            "Көксу",
        ),
        (
            "karatal_koksu",
        ),
    ),
    EntitySeed(
        "Charyn River",
        "river",
        "Almaty Region",
        (
            "Sharyn River",
            "Charyn",
            "Sharyn",
            "Чарын",
            "Шарын",
        ),
        (
            "ili_tributaries_mdpi",
            "moynak_official",
        ),
    ),
    EntitySeed(
        "Shelek River",
        "river",
        "Almaty Region",
        (
            "Chilik River",
            "Chilik",
            "Shilik",
            "Shelek",
            "Шелек",
            "Шілік",
        ),
        (
            "ili_tributaries_mdpi",
            "shelek_bartogay",
        ),
    ),
    EntitySeed(
        "Turgen River",
        "river",
        "Almaty Region",
        (
            "Turgen",
            "Турген",
            "Түрген",
        ),
        (
            "ili_tributaries_mdpi",
            "altyn_emel_waters",
        ),
    ),
    EntitySeed(
        "Issyk River",
        "river",
        "Almaty Region",
        (
            "Esik River",
            "Issyk",
            "Esik",
            "Иссык",
            "Есік",
        ),
        (
            "ili_tributaries_mdpi",
            "altyn_emel_waters",
        ),
    ),
    EntitySeed(
        "Talgar River",
        "river",
        "Almaty Region",
        (
            "Talgar",
            "Талгар",
            "Талғар",
        ),
        (
            "ili_tributaries_mdpi",
            "talgar_kapshagay",
        ),
    ),
    EntitySeed(
        "Kaskelen River",
        "river",
        "Almaty Region",
        (
            "Kaskelen",
            "Каскелен",
            "Қаскелең",
        ),
        (
            "ili_tributaries_mdpi",
        ),
    ),
    EntitySeed(
        "Kurty River",
        "river",
        "Almaty Region",
        (
            "Kurty",
            "Курты",
            "Құрты",
        ),
        (
            "ili_tributaries_mdpi",
        ),
    ),
    EntitySeed(
        "Khorgos River",
        "river",
        "Jetisu Region",
        (
            "Horgos River",
            "Khorgos",
            "Horgos",
            "Хоргос",
            "Қорғас",
        ),
        (
            "ili_tributaries_mdpi",
            "altyn_emel_waters",
        ),
    ),
    EntitySeed(
        "Usek River",
        "river",
        "Jetisu Region",
        (
            "Ussek River",
            "Usek",
            "Усек",
            "Өсек",
        ),
        (
            "ili_tributaries_mdpi",
            "altyn_emel_waters",
        ),
    ),
    EntitySeed(
        "Borokhudzir River",
        "river",
        "Jetisu Region",
        (
            "Borohudzir River",
            "Borokhudzir",
            "Borohudzir",
            "Борохудзир",
        ),
        (
            "ili_tributaries_mdpi",
            "altyn_emel_waters",
        ),
    ),
    EntitySeed(
        "Baskan River",
        "river",
        "Jetisu Region",
        (
            "Baskan",
            "Баскан",
            "Басқан",
        ),
        (
            "altyn_emel_waters",
        ),
    ),
    EntitySeed(
        "Sarkand River",
        "river",
        "Jetisu Region",
        (
            "Sarkand",
            "Сарканд",
            "Сарқан",
        ),
        (
            "altyn_emel_waters",
        ),
    ),
    EntitySeed(
        "Kapshagay Reservoir",
        "reservoir",
        "Almaty Region",
        (
            "Kapchagay Reservoir",
            "Qapshaghai Reservoir",
            "Капшагайское водохранилище",
            "Қапшағай су қоймасы",
        ),
        (
            "kapshagay_official",
            "talgar_kapshagay",
            "samruk_water_sources",
        ),
    ),
    EntitySeed(
        "Bartogay Reservoir",
        "reservoir",
        "Almaty Region",
        (
            "Bartogai Reservoir",
            "Бартогайское водохранилище",
            "Бартоғай су қоймасы",
        ),
        (
            "shelek_bartogay",
        ),
    ),
    EntitySeed(
        "Bestyubinsk Reservoir",
        "reservoir",
        "Almaty Region",
        (
            "Bestubinsk Reservoir",
            "Bestiubinskoye Reservoir",
            "Бестюбинское водохранилище",
        ),
        (
            "moynak_official",
            "samruk_water_sources",
        ),
    ),
)


# Every topology edge is evidence-backed. We deliberately do not infer
# coordinates or undocumented tributary links.
RELATION_SEEDS = (
    ("Ili River", "FLOWS_INTO", "Lake Balkhash",
     ("balkhash_feeders_research", "kapshagay_official")),
    ("Karatal River", "FLOWS_INTO", "Lake Balkhash",
     ("balkhash_feeders_research", "karatal_koksu")),
    ("Aksu River", "FLOWS_INTO", "Lake Balkhash",
     ("balkhash_feeders_research",)),
    ("Lepsy River", "FLOWS_INTO", "Lake Balkhash",
     ("balkhash_feeders_research",)),
    ("Koksu River", "TRIBUTARY_OF", "Karatal River",
     ("karatal_koksu",)),
    ("Charyn River", "TRIBUTARY_OF", "Ili River",
     ("ili_tributaries_mdpi",)),
    ("Shelek River", "TRIBUTARY_OF", "Ili River",
     ("ili_tributaries_mdpi", "shelek_bartogay")),
    ("Turgen River", "TRIBUTARY_OF", "Ili River",
     ("ili_tributaries_mdpi",)),
    ("Issyk River", "TRIBUTARY_OF", "Ili River",
     ("ili_tributaries_mdpi",)),
    ("Talgar River", "TRIBUTARY_OF", "Ili River",
     ("ili_tributaries_mdpi",)),
    ("Kaskelen River", "TRIBUTARY_OF", "Ili River",
     ("ili_tributaries_mdpi",)),
    ("Kurty River", "TRIBUTARY_OF", "Ili River",
     ("ili_tributaries_mdpi",)),
    ("Khorgos River", "TRIBUTARY_OF", "Ili River",
     ("ili_tributaries_mdpi",)),
    ("Usek River", "TRIBUTARY_OF", "Ili River",
     ("ili_tributaries_mdpi",)),
    ("Borokhudzir River", "TRIBUTARY_OF", "Ili River",
     ("ili_tributaries_mdpi",)),
    ("Talgar River", "FLOWS_INTO", "Kapshagay Reservoir",
     ("talgar_kapshagay",)),
    ("Kapshagay Reservoir", "LOCATED_ON", "Ili River",
     ("kapshagay_official",)),
    ("Bartogay Reservoir", "LOCATED_ON", "Shelek River",
     ("shelek_bartogay",)),
    ("Bestyubinsk Reservoir", "LOCATED_ON", "Charyn River",
     ("moynak_official",)),
)


HPP_RESERVOIR_LINKS = (
    (
        (
            "Kapshagay hydroelectric plant",
            "Kapshagay HPP",
            "Kapchagay HPP",
        ),
        "Kapshagay Reservoir",
        (
            "samruk_water_sources",
        ),
    ),
    (
        (
            "Moynak hydroelectric plant",
            "Moynak HPP",
            "Moinak HPP",
        ),
        "Bestyubinsk Reservoir",
        (
            "moynak_official",
            "samruk_water_sources",
        ),
    ),
)


def _norm(value: str) -> str:
    return (
        " ".join(
            str(value or "")
            .casefold()
            .replace("ё", "е")
            .split()
        )
    )


def _assertion_id(
    relation_id_value: str,
    source_key: str,
) -> str:
    return (
        "assert_"
        + uuid.uuid5(
            ASSERTION_NAMESPACE,
            (
                f"{SOURCE_NAME}|"
                f"{relation_id_value}|"
                f"{source_key}"
            ),
        ).hex
    )


def _find_existing(
    registry: EntityRegistry,
    names: tuple[str, ...] | list[str],
    entity_type: str | None = None,
):
    wanted = {
        _norm(name)
        for name in names
    }

    for entity in registry.entities.values():
        if (
            entity_type
            and entity.entity_type
            != entity_type
        ):
            continue

        candidates = {
            _norm(
                entity.canonical_name
            ),
            *(
                _norm(alias)
                for alias
                in getattr(
                    entity,
                    "aliases",
                    [],
                )
            ),
        }

        if wanted & candidates:
            return entity

    return None


def _source_metadata(
    keys: tuple[str, ...],
) -> dict:
    return {
        "source_name": SOURCE_NAME,
        "source_keys": list(keys),
        "sources": [
            SOURCES[key]
            for key in keys
        ],
        "source_backed": True,
        "coordinate_policy": (
            "No coordinates are created by V14.5Q."
        ),
    }


def _ensure_entity(
    registry: EntityRegistry,
    seed: EntitySeed,
):
    existing = _find_existing(
        registry,
        (
            seed.name,
            *seed.aliases,
        ),
        entity_type=
            seed.entity_type,
    )

    if existing is not None:
        aliases = list(
            getattr(
                existing,
                "aliases",
                [],
            )
        )

        for alias in seed.aliases:
            if (
                alias
                not in aliases
                and alias
                != existing.canonical_name
            ):
                aliases.append(alias)

        existing.aliases = aliases

        metadata = dict(
            getattr(
                existing,
                "metadata",
                {},
            )
        )
        metadata.update(
            _source_metadata(
                seed.source_keys
            )
        )
        existing.metadata = metadata

        return existing, False

    entity, created = (
        registry.get_or_create(
            raw_name=seed.name,
            identity_name=seed.name,
            entity_type=
                seed.entity_type,
            region=seed.region,
            asset_id=(
                f"curated:{SOURCE_NAME}:"
                f"{_norm(seed.name)}"
            ),
            source_name=
                SOURCE_NAME,
            evidence_ids=[],
            metadata_updates=
                _source_metadata(
                    seed.source_keys
                ),
        )
    )

    aliases = list(
        getattr(
            entity,
            "aliases",
            [],
        )
    )

    for alias in seed.aliases:
        if (
            alias
            not in aliases
            and alias
            != entity.canonical_name
        ):
            aliases.append(alias)

    entity.aliases = aliases

    return entity, created


def _upsert_relation(
    relations: dict[str, CanonicalRelation],
    assertions: dict[str, CanonicalAssertion],
    *,
    subject,
    predicate: str,
    object_,
    source_keys: tuple[str, ...],
) -> None:
    rid = relation_id(
        subject_entity_id=
            subject.entity_id,
        predicate=predicate,
        object_entity_id=
            object_.entity_id,
    )

    relation_meta = {
        "source_name":
            SOURCE_NAME,
        "source_keys":
            list(
                source_keys
            ),
        "source_backed":
            True,
    }

    if rid not in relations:
        relations[rid] = (
            CanonicalRelation(
                relation_id=rid,
                subject_entity_id=
                    subject.entity_id,
                predicate=predicate,
                object_entity_id=
                    object_.entity_id,
                status="ACTIVE",
                metadata=
                    relation_meta,
            )
        )
    else:
        current = dict(
            relations[rid].metadata
            or {}
        )
        keys = sorted(
            set(
                current.get(
                    "source_keys",
                    []
                )
            )
            | set(source_keys)
        )
        current.update(
            relation_meta
        )
        current[
            "source_keys"
        ] = keys
        relations[
            rid
        ].metadata = current

    for source_key in source_keys:
        source = SOURCES[
            source_key
        ]
        aid = _assertion_id(
            rid,
            source_key,
        )

        assertions[aid] = (
            CanonicalAssertion(
                assertion_id=aid,
                relation_id=rid,
                asset_id=(
                    f"web:{SOURCE_NAME}:"
                    f"{source_key}"
                ),
                source_name=
                    SOURCE_NAME,
                evidence_ids=[],
                confidence=1.0,
                extraction_method=(
                    "curated_source_backed_"
                    "hydrography_v14_5q"
                ),
                source_text=(
                    source[
                        "supports"
                    ]
                ),
                metadata={
                    "source_key":
                        source_key,
                    "source_url":
                        source[
                            "url"
                        ],
                    "source_title":
                        source[
                            "title"
                        ],
                    "curated":
                        True,
                },
            )
        )


def _ensure_region_links(
    registry: EntityRegistry,
    entity_index: dict[str, object],
    relations,
    assertions,
) -> int:
    count = 0

    for seed in ENTITY_SEEDS:
        if seed.region is None:
            continue

        entity = entity_index[
            seed.name
        ]

        region = _find_existing(
            registry,
            (
                seed.region,
            ),
            entity_type="region",
        )

        if region is None:
            region, _ = (
                registry.get_or_create(
                    raw_name=
                        seed.region,
                    identity_name=
                        seed.region,
                    entity_type=
                        "region",
                    region=None,
                    asset_id=(
                        f"curated:{SOURCE_NAME}:"
                        f"{_norm(seed.region)}"
                    ),
                    source_name=
                        SOURCE_NAME,
                    evidence_ids=[],
                    metadata_updates={
                        "source_name":
                            SOURCE_NAME,
                        "source_backed":
                            True,
                    },
                )
            )

        _upsert_relation(
            relations,
            assertions,
            subject=entity,
            predicate=
                "LOCATED_IN",
            object_=region,
            source_keys=
                seed.source_keys[:1]
                or (
                    "altyn_emel_waters",
                ),
        )
        count += 1

    return count


def _ensure_hpp_links(
    registry: EntityRegistry,
    entity_index: dict[str, object],
    relations,
    assertions,
) -> dict:
    linked = 0
    missing = []

    for (
        hpp_names,
        reservoir_name,
        source_keys,
    ) in HPP_RESERVOIR_LINKS:
        hpp = _find_existing(
            registry,
            hpp_names,
            entity_type=
                "hydropower_plant",
        )

        if hpp is None:
            missing.append(
                hpp_names[0]
            )
            continue

        reservoir = (
            entity_index[
                reservoir_name
            ]
        )

        _upsert_relation(
            relations,
            assertions,
            subject=hpp,
            predicate=
                "USES_RESERVOIR",
            object_=reservoir,
            source_keys=
                source_keys,
        )

        linked += 1

    return {
        "hpp_reservoir_links":
            linked,
        "missing_hpp_targets":
            missing,
    }


def apply_hydrography(
    *,
    apply: bool,
) -> dict:
    registry = EntityRegistry()
    store = SemanticStore()

    before_entities = len(
        registry.entities
    )

    relations = {
        relation.relation_id:
            relation
        for relation
        in store.load_relations()
    }
    assertions = {
        assertion.assertion_id:
            assertion
        for assertion
        in store.load_assertions()
    }

    before_relations = len(
        relations
    )
    before_assertions = len(
        assertions
    )

    entity_index = {}
    created = 0
    reused = 0

    for seed in ENTITY_SEEDS:
        entity, was_created = (
            _ensure_entity(
                registry,
                seed,
            )
        )
        entity_index[
            seed.name
        ] = entity

        if was_created:
            created += 1
        else:
            reused += 1

    for (
        subject_name,
        predicate,
        object_name,
        source_keys,
    ) in RELATION_SEEDS:
        _upsert_relation(
            relations,
            assertions,
            subject=
                entity_index[
                    subject_name
                ],
            predicate=
                predicate,
            object_=
                entity_index[
                    object_name
                ],
            source_keys=
                source_keys,
        )

    region_links = (
        _ensure_region_links(
            registry,
            entity_index,
            relations,
            assertions,
        )
    )

    hpp_stats = (
        _ensure_hpp_links(
            registry,
            entity_index,
            relations,
            assertions,
        )
    )

    relation_counts = Counter(
        relation.predicate
        for relation
        in relations.values()
        if (
            relation.metadata
            or {}
        ).get(
            "source_name"
        )
        == SOURCE_NAME
    )

    result = {
        "status":
            (
                "APPLIED"
                if apply
                else "DRY_RUN"
            ),
        "entities_seeded":
            len(
                ENTITY_SEEDS
            ),
        "entities_created":
            created,
        "entities_reused":
            reused,
        "relations_seeded":
            len(
                RELATION_SEEDS
            ),
        "region_links":
            region_links,
        **hpp_stats,
        "source_relation_counts":
            dict(
                sorted(
                    relation_counts.items()
                )
            ),
        "total_entities_before":
            before_entities,
        "total_entities_after":
            len(
                registry.entities
            ),
        "total_relations_before":
            before_relations,
        "total_relations_after":
            len(
                relations
            ),
        "total_assertions_before":
            before_assertions,
        "total_assertions_after":
            len(
                assertions
            ),
        "sources":
            {
                key: value["url"]
                for key, value
                in SOURCES.items()
            },
    }

    if not apply:
        return result

    registry.save()

    store.save(
        relations=list(
            relations.values()
        ),
        assertions=list(
            assertions.values()
        ),
        stats={
            "operation":
                "ili_balkhash_hydrography_v14_5q",
            **{
                key:
                    value
                for key, value
                in result.items()
                if key
                not in {
                    "sources",
                }
            },
        },
    )

    return result


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Build source-backed Ili-Balkhash hydrography "
            "topology without inventing coordinates."
        )
    )
    parser.add_argument(
        "--apply",
        action="store_true",
    )

    args = parser.parse_args()

    result = apply_hydrography(
        apply=args.apply,
    )

    print(
        json.dumps(
            result,
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
