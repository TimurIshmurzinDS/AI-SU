from __future__ import annotations

import copy
import json
from pathlib import Path

from src.web_assets.bronze import (
    WebBronzeAssetStore,
)
from src.web_assets.source_adapters import discover_with_source_adapter
from src.web_assets.discovery import (
    WebAssetDiscovery,
)
from src.web_assets.lineage import (
    lineage_record,
)
from src.web_assets.models import (
    AssetRunSummary,
    StoredAsset,
)
from src.web_assets.parser_bridge import (
    ExistingParserBridge,
    ExtractedArtifactStore,
)
from src.web_assets.policies import (
    POLICIES,
)
from src.web_assets.state import (
    WebAssetStateStore,
)
from src.web_assets.zip_safety import (
    SafeZipExtractor,
)


RETRY_PARSE_STATUSES = {
    "PARSER_BRIDGE_UNAVAILABLE",
    "PARSE_FAILED",
    "DOWNLOADED",
}


class WebAssetPipelineService:
    def __init__(
        self,
    ):
        self.discovery = (
            WebAssetDiscovery(
                max_depth=1
            )
        )

        self.bronze = (
            WebBronzeAssetStore()
        )

        self.state_store = (
            WebAssetStateStore()
        )

        self.parser = (
            ExistingParserBridge()
        )

        self.extracted = (
            ExtractedArtifactStore()
        )

        self.zip_extractor = (
            SafeZipExtractor()
        )

    @staticmethod
    def _eligible(
        assets,
    ):
        return [
            asset
            for asset
            in assets
            if (
                asset.allowed_host
                and asset.allowed_type
                and asset.status
                != "REJECTED"
            )
        ]

    def _parse_one(
        self,
        *,
        stored: StoredAsset,
        summary: AssetRunSummary,
    ):
        parse_result = (
            self.parser.parse(
                stored.bronze_path,
                source_name=(
                    stored.source_name
                ),
                source_url=(
                    stored.child_url
                ),
                mime_type=(
                    stored.mime_type
                ),
                sha256=(
                    stored.sha256
                ),
                size_bytes=(
                    stored.bytes
                ),
                asset_id=(
                    stored.asset_id
                ),
            )
        )

        status = (
            parse_result[
                "status"
            ]
        )

        stored.parser_name = (
            parse_result.get(
                "parser"
            )
        )

        extracted_path = (
            self.extracted.save(
                asset_id=(
                    stored.asset_id
                ),
                parse_result=(
                    parse_result
                ),
            )
        )

        stored.extracted_path = str(
            extracted_path
        )

        if status == "PARSED":
            stored.status = "PARSED"
            summary.parsed += 1

        elif (
            status
            == "PARSER_BRIDGE_UNAVAILABLE"
        ):
            stored.status = (
                "PARSER_BRIDGE_UNAVAILABLE"
            )

            summary.parser_bridge_unavailable += 1

        else:
            stored.status = "PARSE_FAILED"
            summary.parse_failed += 1

        return parse_result

    def _handle_zip(
        self,
        *,
        stored: StoredAsset,
        summary: AssetRunSummary,
    ):
        if stored.extension != ".zip":
            return None

        output_root = (
            Path(
                "storage/extracted/web_assets"
            )
            / stored.asset_id
            / "zip_members"
        )

        result = (
            self.zip_extractor
            .inspect_and_extract(
                zip_path=stored.bronze_path,
                output_root=output_root,
            )
        )

        summary.zip_members_discovered += (
            result[
                "members_discovered"
            ]
        )

        summary.zip_members_extracted += (
            result[
                "members_extracted"
            ]
        )

        summary.zip_members_rejected += (
            result[
                "members_rejected"
            ]
        )

        member_results = []

        for member_path in (
            result[
                "extracted"
            ]
        ):
            member = Path(member_path)

            member_results.append(
                {
                    "path":
                    member_path,

                    "parse":
                    self.parser.parse(
                        member_path,
                        source_name=(
                            stored.source_name
                        ),
                        source_url=(
                            stored.child_url
                            + "#"
                            + member.name
                        ),
                        mime_type=None,
                        sha256=None,
                        size_bytes=(
                            member.stat().st_size
                            if member.exists()
                            else None
                        ),
                        asset_id=None,
                    ),
                }
            )

        result[
            "member_parse_results"
        ] = member_results

        manifest = (
            output_root.parent
            / "zip_manifest.json"
        )

        manifest.write_text(
            json.dumps(
                result,
                ensure_ascii=False,
                indent=2,
                default=str,
            ),
            encoding="utf-8",
        )

        return result

    def _retry_existing_parse(
        self,
        *,
        previous_asset_id: str,
        state: dict,
        parse_assets: bool,
        summary: AssetRunSummary,
    ):
        payload = (
            state[
                "assets"
            ].get(
                previous_asset_id
            )
        )

        if not payload:
            return None

        stored = (
            StoredAsset.model_validate(
                payload
            )
        )

        if (
            not parse_assets
            or stored.status
            not in RETRY_PARSE_STATUSES
        ):
            return stored

        bronze_path = Path(
            stored.bronze_path
        )

        if not bronze_path.exists():
            return stored

        self._handle_zip(
            stored=stored,
            summary=summary,
        )

        self._parse_one(
            stored=stored,
            summary=summary,
        )

        state[
            "assets"
        ][
            stored.asset_id
        ] = (
            stored.model_dump(
                mode="json"
            )
        )

        return stored

    def run(
        self,
        *,
        apply: bool,
        parse_assets: bool = True,
    ):
        mode = (
            "APPLY"
            if apply
            else "DRY_RUN"
        )

        summary = AssetRunSummary(
            mode=mode
        )

        prior_state = (
            self.state_store.load()
        )

        state = copy.deepcopy(
            prior_state
        )

        source_results = {}

        for source_name, policy in (
            POLICIES.items()
        ):
            discovery_adapter_name = "generic_v13_7"

            try:
                discovered, discovery_adapter_name = (
                    discover_with_source_adapter(
                        policy=policy,
                        generic_discovery=self.discovery,
                    )
                )
            except Exception as exc:
                print(
                    f"[SOURCE_UNAVAILABLE] {source_name}: "
                    f"{type(exc).__name__}: {exc}"
                )

                source_results[source_name] = {
                    "source_name": source_name,
                    "status": "SOURCE_UNAVAILABLE",
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                    "discovered": [],
                    "assets": [],
                }

                # One unavailable website must never abort
                # processing of the remaining configured sources.
                continue

            discovered = discovered[
                :
                policy.max_assets_per_run
            ]

            eligible = (
                self._eligible(
                    discovered
                )
            )

            summary.discovered += len(
                discovered
            )

            summary.eligible += len(
                eligible
            )

            summary.rejected += (
                len(discovered)
                - len(eligible)
            )

            source_result = {
                "source_name":
                source_name,

                "discovery_adapter":
                discovery_adapter_name,

                "discovered":
                [
                    item.model_dump(
                        mode="json"
                    )
                    for item
                    in discovered
                ],

                "assets":
                [],
            }

            for candidate in eligible:
                previous_asset_id = (
                    state[
                        "by_url"
                    ].get(
                        candidate.child_url
                    )
                )

                if previous_asset_id:
                    summary.reused_url += 1

                    if apply and parse_assets:
                        existing_payload = state.get("assets", {}).get(previous_asset_id, {})
                        existing_status = existing_payload.get("status")
                        if existing_status in RETRY_PARSE_STATUSES:
                            print(f"[REPARSE] {source_name} {existing_payload.get('filename', candidate.child_url)} status={existing_status}")

                    existing = None

                    if apply:
                        existing = (
                            self._retry_existing_parse(
                                previous_asset_id=(
                                    previous_asset_id
                                ),
                                state=state,
                                parse_assets=(
                                    parse_assets
                                ),
                                summary=summary,
                            )
                        )

                    if existing:
                        payload = (
                            existing.model_dump(
                                mode="json"
                            )
                        )

                        payload[
                            "status_before_reuse"
                        ] = (
                            prior_state
                            .get(
                                "assets",
                                {}
                            )
                            .get(
                                previous_asset_id,
                                {}
                            )
                            .get(
                                "status"
                            )
                        )

                        source_result[
                            "assets"
                        ].append(
                            payload
                        )
                    else:
                        source_result[
                            "assets"
                        ].append(
                            {
                                "status":
                                "REUSED_URL",

                                "child_url":
                                candidate.child_url,

                                "asset_id":
                                previous_asset_id,
                            }
                        )

                    continue

                summary.planned_downloads += 1

                if not apply:
                    source_result[
                        "assets"
                    ].append(
                        {
                            "status":
                            "PLANNED",

                            "child_url":
                            candidate.child_url,

                            "anchor_text":
                            candidate.anchor_text,

                            "extension":
                            candidate.extension,

                            "classified_type":
                            candidate.classified_type,
                        }
                    )

                    continue

                print(f"[DOWNLOAD] {source_name} {candidate.child_url}")

                try:
                    stored = (
                        self.bronze.download(
                            asset=candidate,
                            policy=policy,
                        )
                    )

                except Exception as exc:
                    summary.rejected += 1

                    source_result[
                        "assets"
                    ].append(
                        {
                            "status":
                            "REJECTED",

                            "child_url":
                            candidate.child_url,

                            "reason":
                            "DOWNLOAD_FAILED",

                            "error":
                            str(exc),
                        }
                    )

                    continue

                duplicate_asset_id = (
                    state[
                        "by_sha256"
                    ].get(
                        stored.sha256
                    )
                )

                if duplicate_asset_id:
                    stored.status = (
                        "REUSED_CONTENT"
                    )

                    stored.duplicate_of_asset_id = (
                        duplicate_asset_id
                    )

                    summary.reused_content += 1
                else:
                    summary.downloaded += 1

                    state[
                        "by_sha256"
                    ][
                        stored.sha256
                    ] = (
                        stored.asset_id
                    )

                state[
                    "by_url"
                ][
                    candidate.child_url
                ] = (
                    stored.asset_id
                )

                lineage = (
                    lineage_record(
                        parent_url=(
                            candidate.parent_url
                        ),
                        child_asset_id=(
                            stored.asset_id
                        ),
                        child_url=(
                            candidate.child_url
                        ),
                        source_name=(
                            source_name
                        ),
                        anchor_text=(
                            candidate.anchor_text
                        ),
                    )
                )

                state[
                    "lineage"
                ][
                    lineage[
                        "lineage_id"
                    ]
                ] = lineage

                if (
                    stored.status
                    != "REUSED_CONTENT"
                    and parse_assets
                ):
                    self._handle_zip(
                        stored=stored,
                        summary=summary,
                    )

                    self._parse_one(
                        stored=stored,
                        summary=summary,
                    )

                state[
                    "assets"
                ][
                    stored.asset_id
                ] = (
                    stored.model_dump(
                        mode="json"
                    )
                )

                source_result[
                    "assets"
                ].append(
                    stored.model_dump(
                        mode="json"
                    )
                )

            source_results[
                source_name
            ] = source_result

        if apply:
            self.state_store.save(
                state
            )

            summary.state_written = True

        result = {
            "mode":
            mode,

            "summary":
            summary.model_dump(
                mode="json"
            ),

            "sources":
            source_results,

            "state_counts":
            {
                "urls":
                len(
                    state[
                        "by_url"
                    ]
                ),

                "contents":
                len(
                    state[
                        "by_sha256"
                    ]
                ),

                "assets":
                len(
                    state[
                        "assets"
                    ]
                ),

                "lineage":
                len(
                    state[
                        "lineage"
                    ]
                ),
            },

            "safety":
            {
                "canonical_written":
                False,

                "dwh_written":
                False,

                "graphdb_written":
                False,

                "blind_auto_canonicalization":
                False,
            },
        }

        target = Path(
            "storage/web_assets/"
            + (
                "apply.json"
                if apply
                else "dry_run.json"
            )
        )

        target.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        target.write_text(
            json.dumps(
                result,
                ensure_ascii=False,
                indent=2,
                default=str,
            ),
            encoding="utf-8",
        )

        return (
            result,
            target,
        )

    def inspect_state(
        self,
    ):
        return (
            self.state_store.load()
        )
