from src.domain.kazhydromet.product import (
    get_kazhydromet_product,
    is_kazhydromet_hydrology_asset,
)
from src.domain.kazhydromet.extractor import (
    KazhydrometHydrologyExtractor,
)
from src.domain.kazhydromet.silver import (
    KazhydrometSilverStore,
)
from src.extraction.store import (
    ExtractedStore,
)
from src.storage.catalog import (
    AssetCatalog,
)


class KazhydrometDomainService:
    def __init__(self):
        self.catalog = (
            AssetCatalog()
        )

        self.extracted = (
            ExtractedStore()
        )

        self.extractor = (
            KazhydrometHydrologyExtractor()
        )

        self.silver = (
            KazhydrometSilverStore()
        )

    def process_asset(
        self,
        asset_id: str,
    ):
        asset = (
            self.catalog.find_asset(
                asset_id
            )
        )

        if (
            not asset.source_name
            or asset.source_name
            .casefold()
            .strip()
            != "kazhydromet"
        ):
            raise ValueError(
                f"Asset {asset_id} "
                f"is not marked as "
                f"Kazhydromet."
            )

        if not is_kazhydromet_hydrology_asset(asset):
            raise ValueError(
                f"Asset {asset_id} is Kazhydromet product "
                f"'{get_kazhydromet_product(asset)}', not legacy hydrology."
            )

        document = (
            self.extracted.load(
                asset_id
            )
        )

        result = (
            self.extractor.extract(
                asset,
                document,
            )
        )

        outputs = (
            self.silver.save(
                result
            )
        )

        return (
            result,
            outputs,
        )

    def process_all(
        self,
    ) -> list[dict]:
        results = []

        assets = (
            self.catalog
            .find_by_source(
                "kazhydromet"
            )
        )

        assets = [
            asset
            for asset in assets
            if is_kazhydromet_hydrology_asset(asset)
        ]

        for asset in assets:
            try:
                result, outputs = (
                    self.process_asset(
                        asset.asset_id
                    )
                )

                results.append(
                    {
                        "asset_id":
                        asset.asset_id,

                        "date":
                        (
                            result
                            .publication_date
                            .isoformat()
                        ),

                        "region":
                        result.region,

                        "hydrology_rows":
                        len(
                            result.hydrology
                        ),

                        "reservoir_rows":
                        len(
                            result.reservoirs
                        ),

                        "warnings":
                        ",".join(
                            result.warnings
                        ),

                        "manifest":
                        str(
                            outputs[
                                "manifest"
                            ]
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
                        (
                            asset
                            .publication_date
                            .isoformat()
                            if (
                                asset
                                .publication_date
                            )
                            else ""
                        ),

                        "region":
                        (
                            asset
                            .region_hint
                            or ""
                        ),

                        "hydrology_rows":
                        0,

                        "reservoir_rows":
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
