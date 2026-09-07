from __future__ import annotations

from collections import Counter

from src.facts.store import (
    CandidateFactStore,
)
from src.storage.catalog import (
    AssetCatalog,
)
from src.validation.cross_field import (
    CrossFieldValidator,
)
from src.validation.engine import (
    ValidationEngine,
)
from src.validation.store import (
    ValidationStore,
)


class ValidationService:
    def __init__(self):
        self.catalog = (
            AssetCatalog()
        )

        self.candidates = (
            CandidateFactStore()
        )

        self.engine = (
            ValidationEngine()
        )

        self.cross_field = (
            CrossFieldValidator()
        )

        self.store = (
            ValidationStore()
        )

    def validate_asset(
        self,
        asset_id: str,
    ):
        asset = (
            self.catalog.find_asset(
                asset_id
            )
        )

        candidates = (
            self.candidates.load(
                asset_id
            )
        )

        if not candidates:
            raise RuntimeError(
                (
                    "No Candidate Facts found for "
                    f"{asset_id}. Run build-candidates first."
                )
            )

        items = [
            self.engine.validate(
                candidate,
                asset=asset,
            )
            for candidate
            in candidates
        ]

        items = (
            self.cross_field
            .apply(
                items
            )
        )

        decisions = Counter(
            item.decision
            for item
            in items
        )

        issue_codes = Counter(
            issue.code
            for item
            in items
            for issue
            in item.issues
        )

        stats = {
            "candidate_count":
            len(
                candidates
            ),

            "decisions":
            dict(
                decisions
            ),

            "issue_codes":
            dict(
                issue_codes
            ),
        }

        outputs = (
            self.store.save(
                asset_id,
                items,
                stats=stats,
            )
        )

        return (
            items,
            outputs,
            stats,
        )

    def validate_source(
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
                    items,
                    outputs,
                    stats,
                ) = (
                    self.validate_asset(
                        asset.asset_id
                    )
                )

                decisions = (
                    stats[
                        "decisions"
                    ]
                )

                results.append(
                    {
                        "status":
                        "ok",

                        "asset_id":
                        asset.asset_id,

                        "region":
                        (
                            asset.region_hint
                            or ""
                        ),

                        "date":
                        (
                            asset
                            .publication_date
                            .isoformat()
                            if asset
                            .publication_date
                            else ""
                        ),

                        "total":
                        len(
                            items
                        ),

                        "validated":
                        decisions.get(
                            "VALIDATED",
                            0,
                        ),

                        "review":
                        decisions.get(
                            "REVIEW",
                            0,
                        ),

                        "rejected":
                        decisions.get(
                            "REJECTED",
                            0,
                        ),

                        "manifest":
                        str(
                            outputs[1]
                        ),
                    }
                )

            except Exception as exc:
                results.append(
                    {
                        "status":
                        f"failed: {exc}",

                        "asset_id":
                        asset.asset_id,

                        "region":
                        (
                            asset.region_hint
                            or ""
                        ),

                        "date":
                        "",

                        "total":
                        0,

                        "validated":
                        0,

                        "review":
                        0,

                        "rejected":
                        0,

                        "manifest":
                        "",
                    }
                )

        return results
