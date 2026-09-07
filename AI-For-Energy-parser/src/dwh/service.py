from __future__ import annotations

from src.dwh.loader import DWHLoader
from src.storage.catalog import AssetCatalog


class DWHService:
    def __init__(self):
        self.loader = DWHLoader()
        self.catalog = AssetCatalog()

    def init_schema(self):
        self.loader.init_schema()

    def load_asset(
        self,
        asset_id: str,
    ):
        return self.loader.load_asset(
            asset_id
        )

    def load_source(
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
                results.append(
                    self.loader
                    .load_asset(
                        asset.asset_id
                    )
                )
            except Exception as exc:
                from src.dwh.loader import LoadResult

                results.append(
                    LoadResult(
                        asset_id=(
                            asset.asset_id
                        ),
                        source_name=(
                            asset.source_name
                            or source_name
                        ),
                        canonical_facts=0,
                        loaded_facts=0,
                        loaded_entities=0,
                        loaded_provenance=0,
                        status="failed",
                        message=str(exc),
                    )
                )

        return results
