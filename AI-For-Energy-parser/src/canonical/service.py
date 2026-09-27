from __future__ import annotations

from collections import Counter

from src.canonical.builder import CanonicalBuilder
from src.canonical.entity_registry import EntityRegistry
from src.canonical.store import CanonicalStore
from src.storage.catalog import AssetCatalog
from src.validation.store import ValidationStore


class CanonicalizationService:
    def __init__(self):
        self.catalog = AssetCatalog()
        self.validated = ValidationStore()
        self.registry = EntityRegistry()
        self.builder = CanonicalBuilder(self.registry)
        self.store = CanonicalStore()

    def build_asset(self, asset_id: str, *, persist_registry: bool = True):
        asset = self.catalog.find_asset(asset_id)
        items = self.validated.load(asset_id)

        if not items:
            raise RuntimeError(
                f"No validated facts found for {asset_id}. "
                "Run validate-asset or validate-source first."
            )

        facts, stats = self.builder.build(
            asset=asset,
            validated_items=items,
            persist_registry=persist_registry,
        )

        outputs = self.store.save_asset(
            asset_id,
            facts,
            stats=stats,
        )

        return facts, outputs, stats

    def build_source(self, source_name: str):
        results = []

        for asset in self.catalog.find_by_source(source_name):
            try:
                facts, outputs, stats = self.build_asset(
                    asset.asset_id
                )

                domains = Counter(
                    fact.domain
                    for fact in facts
                )

                results.append({
                    "status": "ok",
                    "asset_id": asset.asset_id,
                    "region": asset.region_hint or "",
                    "date": (
                        asset.publication_date.isoformat()
                        if asset.publication_date
                        else ""
                    ),
                    "facts": len(facts),
                    "entities_created":
                        stats["created_entities"],
                    "entities_reused":
                        stats["reused_entities"],
                    "domains": dict(domains),
                    "manifest": str(outputs[1]),
                })

            except Exception as exc:
                results.append({
                    "status": f"failed: {exc}",
                    "asset_id": asset.asset_id,
                    "region": asset.region_hint or "",
                    "date": "",
                    "facts": 0,
                    "entities_created": 0,
                    "entities_reused": 0,
                    "domains": {},
                    "manifest": "",
                })

        return results
