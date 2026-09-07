from collections import Counter

from src.extraction.evidence_store import (
    EvidenceStore,
)
from src.facts.adapters.registry import (
    SourceFactAdapterRegistry,
)
from src.facts.corroboration import (
    FactCorroborator,
)
from src.facts.dedup import (
    FactDeduplicator,
)
from src.facts.entity_repair.registry import (
    EntityRepairRegistry,
)
from src.facts.generic_table_extractor import (
    GenericTableFactExtractor,
)
from src.facts.metadata_extractor import (
    MetadataFactExtractor,
)
from src.facts.record_extractor import (
    RecordFactExtractor,
)
from src.facts.spatial_extractor import (
    SpatialFactExtractor,
)
from src.facts.store import (
    CandidateFactStore,
)
from src.facts.text_extractor import (
    TextFactExtractor,
)
from src.facts.text_quality import (
    TextQualityAnalyzer,
)
from src.facts.text_reconstruction import (
    TextReconstructionService,
)
from src.storage.catalog import (
    AssetCatalog,
)


class CandidateFactService:
    """
    Multi-source, multi-channel semantic extraction.

    Specialized source adapters improve semantics when available.
    Unknown/new sources still receive generic extraction.

    V7.4 also:
    - reconstructs contextual OCR text evidence;
    - safely corroborates unique structured facts with text/OCR evidence.
    """

    def __init__(self):
        self.catalog = (
            AssetCatalog()
        )

        self.evidence = (
            EvidenceStore()
        )

        self.reconstruction = (
            TextReconstructionService(
                self.evidence
            )
        )

        self.adapters = (
            SourceFactAdapterRegistry()
        )

        self.generic_tables = (
            GenericTableFactExtractor()
        )

        self.metadata = (
            MetadataFactExtractor()
        )

        self.text = (
            TextFactExtractor()
        )

        self.text_quality = (
            TextQualityAnalyzer()
        )

        self.records = (
            RecordFactExtractor()
        )

        self.spatial = (
            SpatialFactExtractor()
        )

        self.dedup = (
            FactDeduplicator()
        )

        self.corroborator = (
            FactCorroborator()
        )

        self.entity_repairs = (
            EntityRepairRegistry()
        )

        self.store = (
            CandidateFactStore()
        )

    def build_asset(
        self,
        asset_id: str,
    ):
        asset = (
            self.catalog
            .find_asset(
                asset_id
            )
        )

        evidence = (
            self.evidence.load(
                asset_id
            )
        )

        # If OCR exists, derive contextual text evidence idempotently.
        (
            evidence,
            reconstruction_stats,
        ) = (
            self.reconstruction
            .ensure(
                asset_id,
                evidence,
            )
        )

        by_kind = Counter(
            unit.kind
            for unit
            in evidence
        )

        channel_facts = {
            "metadata": [],
            "text": [],
            "table": [],
            "record": [],
            "spatial": [],
        }

        for unit in evidence:
            if (
                unit.kind
                == "metadata"
            ):
                channel_facts[
                    "metadata"
                ].extend(
                    self.metadata
                    .extract(
                        unit
                    )
                )

        for unit in evidence:
            if unit.kind not in {
                "text_block",
                "ocr_text_block",
                "reconstructed_text_block",
            }:
                continue

            channel_facts[
                "text"
            ].extend(
                self.text.extract(
                    unit,
                    publication_date=(
                        asset
                        .publication_date
                    ),
                    region=(
                        asset
                        .region_hint
                    ),
                )
            )

        adapter = (
            self.adapters.match(
                asset
            )
        )

        if (
            adapter
            is not None
        ):
            channel_facts[
                "table"
            ].extend(
                adapter.extract(
                    asset,
                    evidence,
                )
            )

            table_mode = (
                f"adapter:"
                f"{adapter.name}"
            )

        else:
            for unit in evidence:
                if (
                    unit.kind
                    != "table_row"
                ):
                    continue

                channel_facts[
                    "table"
                ].extend(
                    self.generic_tables
                    .extract(
                        unit,
                        observation_date=(
                            asset
                            .publication_date
                        ),
                        region=(
                            asset
                            .region_hint
                        ),
                    )
                )

            table_mode = (
                "generic_fallback"
            )

        for unit in evidence:
            if (
                unit.kind
                != "record"
            ):
                continue

            channel_facts[
                "record"
            ].extend(
                self.records.extract(
                    unit,
                    observation_date=(
                        asset
                        .publication_date
                    ),
                    region=(
                        asset
                        .region_hint
                    ),
                )
            )

        for unit in evidence:
            if (
                unit.kind
                != "spatial_feature"
            ):
                continue

            channel_facts[
                "spatial"
            ].extend(
                self.spatial.extract(
                    unit,
                    observation_date=(
                        asset
                        .publication_date
                    ),
                    region=(
                        asset
                        .region_hint
                    ),
                )
            )

        all_facts = []

        for facts in (
            channel_facts
            .values()
        ):
            all_facts.extend(
                facts
            )

        facts = (
            self.dedup.merge(
                all_facts
            )
        )

        (
            facts,
            corroboration_stats,
        ) = (
            self.corroborator
            .corroborate(
                facts
            )
        )

        repair_adapter = (
            self.entity_repairs.match(
                asset
            )
        )

        entity_repair_stats = {
            "status": "not_applicable",
            "repaired_entities": 0,
        }

        if repair_adapter is not None:
            (
                facts,
                entity_repair_stats,
            ) = repair_adapter.repair(
                asset,
                evidence,
                facts,
            )

        # Corroboration may add evidence to structured facts while consuming an
        # exact text duplicate. A final deterministic merge keeps the output
        # stable if several channels converged on the same candidate.
        facts = (
            self.dedup.merge(
                facts
            )
        )

        text_quality = (
            self.text_quality
            .analyze(
                evidence
            )
        )

        warnings = []

        if (
            text_quality[
                "ocr_recommended"
            ]
            and by_kind.get(
                "ocr_text_block",
                0,
            )
            == 0
        ):
            warnings.append(
                "OCR_REQUIRED_FOR_TEXT_LAYER"
            )

        pending_channels = {
            "ocr_text":
            (
                text_quality[
                    "ocr_recommended"
                ]
                and by_kind.get(
                    "ocr_text_block",
                    0,
                )
                == 0
            ),

            "vision_images":
            by_kind.get(
                "image",
                0,
            ),
        }

        channel_stats = {
            "evidence_counts":
            dict(
                by_kind
            ),

            "table_mode":
            table_mode,

            "matched_adapter":
            (
                adapter.name
                if adapter
                else None
            ),

            "text_quality":
            text_quality,

            "text_reconstruction":
            reconstruction_stats,

            "corroboration":
            corroboration_stats,

            "entity_repair":
            entity_repair_stats,

            "facts_by_channel": {
                channel:
                len(items)
                for (
                    channel,
                    items,
                )
                in channel_facts
                .items()
            },

            "facts_after_dedup":
            len(facts),
        }

        outputs = (
            self.store.save(
                asset_id,
                facts,
                channel_stats=(
                    channel_stats
                ),
                warnings=(
                    warnings
                ),
                pending_channels=(
                    pending_channels
                ),
            )
        )

        return (
            facts,
            outputs,
            channel_stats,
            warnings,
            pending_channels,
        )

    def build_source(
        self,
        source_name: str,
    ):
        results = []

        for asset in (
            self.catalog
            .find_by_source(
                source_name
            )
        ):
            try:
                (
                    facts,
                    outputs,
                    channel_stats,
                    warnings,
                    pending,
                ) = (
                    self.build_asset(
                        asset.asset_id
                    )
                )

                by_channel = (
                    channel_stats[
                        "facts_by_channel"
                    ]
                )

                corroboration = (
                    channel_stats.get(
                        "corroboration",
                        {}
                    )
                )

                reconstruction = (
                    channel_stats.get(
                        "text_reconstruction",
                        {}
                    )
                )

                entity_repair = (
                    channel_stats.get(
                        "entity_repair",
                        {}
                    )
                )

                results.append(
                    {
                        "asset_id":
                        asset.asset_id,

                        "date":
                        (
                            asset
                            .publication_date
                            .isoformat()
                            if asset
                            .publication_date
                            else ""
                        ),

                        "region":
                        asset.region_hint
                        or "",

                        "facts":
                        len(facts),

                        "metadata_facts":
                        by_channel.get(
                            "metadata",
                            0,
                        ),

                        "table_facts":
                        by_channel.get(
                            "table",
                            0,
                        ),

                        "text_facts":
                        by_channel.get(
                            "text",
                            0,
                        ),

                        "record_facts":
                        by_channel.get(
                            "record",
                            0,
                        ),

                        "spatial_facts":
                        by_channel.get(
                            "spatial",
                            0,
                        ),

                        "reconstructed":
                        reconstruction.get(
                            "reconstructed_blocks",
                            0,
                        ),

                        "corroborated":
                        corroboration.get(
                            "corroborated_text_facts",
                            0,
                        ),

                        "ambiguous":
                        corroboration.get(
                            "ambiguous_text_facts",
                            0,
                        ),

                        "entity_repair_status":
                        entity_repair.get(
                            "status",
                            "",
                        ),

                        "repaired_entities":
                        entity_repair.get(
                            "repaired_entities",
                            0,
                        ),

                        "adapter":
                        channel_stats.get(
                            "matched_adapter"
                        )
                        or "generic",

                        "ocr":
                        pending.get(
                            "ocr_text",
                            False,
                        ),

                        "images":
                        pending.get(
                            "vision_images",
                            0,
                        ),

                        "warnings":
                        ",".join(
                            warnings
                        ),

                        "manifest":
                        str(
                            outputs[1]
                        ),

                        "status":
                        "ok",
                    }
                )

            except Exception as exc:
                results.append(
                    {
                        "asset_id":
                        asset.asset_id,

                        "date":
                        "",

                        "region":
                        asset.region_hint
                        or "",

                        "facts":
                        0,

                        "metadata_facts":
                        0,

                        "table_facts":
                        0,

                        "text_facts":
                        0,

                        "record_facts":
                        0,

                        "spatial_facts":
                        0,

                        "reconstructed":
                        0,

                        "corroborated":
                        0,

                        "ambiguous":
                        0,

                        "entity_repair_status":
                        "",

                        "repaired_entities":
                        0,

                        "adapter":
                        "",

                        "ocr":
                        False,

                        "images":
                        0,

                        "warnings":
                        "",

                        "manifest":
                        "",

                        "status":
                        f"failed: {exc}",
                    }
                )

        return results
