from __future__ import annotations

from datetime import datetime, timezone

from src.web_refresh.identity import (
    fact_identity_key,
    fact_value_signature,
)


class WebChangeDetector:
    def compare(
        self,
        *,
        current_facts: list[dict],
        prior_state: dict,
        snapshot_by_source: dict[str, str],
    ):
        now = (
            datetime.now(
                timezone.utc
            )
            .isoformat()
        )

        prior_facts = (
            prior_state.get(
                "facts",
                {}
            )
        )

        new_state = {
            "facts":
            {
                key:
                dict(
                    value
                )
                for key, value
                in prior_facts.items()
            },

            "sources":
            dict(
                prior_state.get(
                    "sources",
                    {}
                )
            ),
        }

        events = []

        seen_keys = set()

        for fact in current_facts:
            identity_key = (
                fact_identity_key(
                    fact
                )
            )

            signature = (
                fact_value_signature(
                    fact
                )
            )

            seen_keys.add(
                identity_key
            )

            previous = (
                prior_facts.get(
                    identity_key
                )
            )

            snapshot_sha256 = (
                snapshot_by_source.get(
                    fact[
                        "source_name"
                    ]
                )
            )

            if previous is None:
                version = 1

                entry = self._entry(
                    fact=fact,
                    identity_key=identity_key,
                    signature=signature,
                    snapshot_sha256=snapshot_sha256,
                    now=now,
                    version=version,
                    status="CURRENT",
                )

                new_state[
                    "facts"
                ][
                    identity_key
                ] = entry

                events.append(
                    {
                        "event":
                        "NEW",

                        "identity_key":
                        identity_key,

                        "canonical_fact_id":
                        fact[
                            "canonical_fact_id"
                        ],

                        "source_name":
                        fact[
                            "source_name"
                        ],

                        "parameter":
                        fact[
                            "parameter"
                        ],

                        "old_value":
                        None,

                        "new_value":
                        fact.get(
                            "value"
                        )
                        if fact.get(
                            "value"
                        )
                        is not None
                        else fact.get(
                            "value_text"
                        ),
                    }
                )

                continue

            previous_signature = (
                previous.get(
                    "value_signature"
                )
            )

            if (
                previous_signature
                == signature
            ):
                updated = dict(
                    previous
                )

                updated[
                    "last_seen_at"
                ] = now

                updated[
                    "snapshot_sha256"
                ] = snapshot_sha256

                if (
                    updated.get(
                        "status"
                    )
                    == "STALE"
                ):
                    updated[
                        "status"
                    ] = "CURRENT"

                new_state[
                    "facts"
                ][
                    identity_key
                ] = updated

                events.append(
                    {
                        "event":
                        "UNCHANGED",

                        "identity_key":
                        identity_key,

                        "canonical_fact_id":
                        fact[
                            "canonical_fact_id"
                        ],

                        "source_name":
                        fact[
                            "source_name"
                        ],

                        "parameter":
                        fact[
                            "parameter"
                        ],
                    }
                )

                continue

            old_fact_id = (
                previous.get(
                    "canonical_fact_id"
                )
            )

            version = int(
                previous.get(
                    "version",
                    1,
                )
            ) + 1

            entry = self._entry(
                fact=fact,
                identity_key=identity_key,
                signature=signature,
                snapshot_sha256=snapshot_sha256,
                now=now,
                version=version,
                status="CURRENT",
            )

            entry[
                "supersedes"
            ] = old_fact_id

            entry[
                "history"
            ] = list(
                previous.get(
                    "history",
                    []
                )
            )

            historical_previous = dict(
                previous
            )

            historical_previous[
                "status"
            ] = "SUPERSEDED"

            historical_previous[
                "superseded_by"
            ] = fact[
                "canonical_fact_id"
            ]

            entry[
                "history"
            ].append(
                historical_previous
            )

            new_state[
                "facts"
            ][
                identity_key
            ] = entry

            events.append(
                {
                    "event":
                    "CHANGED",

                    "identity_key":
                    identity_key,

                    "source_name":
                    fact[
                        "source_name"
                    ],

                    "parameter":
                    fact[
                        "parameter"
                    ],

                    "old_canonical_fact_id":
                    old_fact_id,

                    "new_canonical_fact_id":
                    fact[
                        "canonical_fact_id"
                    ],

                    "old_value":
                    previous.get(
                        "value"
                    )
                    if previous.get(
                        "value"
                    )
                    is not None
                    else previous.get(
                        "value_text"
                    ),

                    "new_value":
                    fact.get(
                        "value"
                    )
                    if fact.get(
                        "value"
                    )
                    is not None
                    else fact.get(
                        "value_text"
                    ),

                    "version":
                    version,
                }
            )

        for identity_key, previous in (
            prior_facts.items()
        ):
            if (
                identity_key
                in seen_keys
            ):
                continue

            updated = dict(
                previous
            )

            updated[
                "status"
            ] = "MISSING"

            new_state[
                "facts"
            ][
                identity_key
            ] = updated

            events.append(
                {
                    "event":
                    "MISSING",

                    "identity_key":
                    identity_key,

                    "source_name":
                    previous.get(
                        "source_name"
                    ),

                    "parameter":
                    previous.get(
                        "parameter"
                    ),

                    "canonical_fact_id":
                    previous.get(
                        "canonical_fact_id"
                    ),
                }
            )

        return (
            events,
            new_state,
        )

    @staticmethod
    def _entry(
        *,
        fact: dict,
        identity_key: str,
        signature: str,
        snapshot_sha256: str | None,
        now: str,
        version: int,
        status: str,
    ) -> dict:
        return {
            "identity_key":
            identity_key,

            "value_signature":
            signature,

            "canonical_fact_id":
            fact[
                "canonical_fact_id"
            ],

            "global_entity_id":
            fact[
                "global_entity_id"
            ],

            "subject_name":
            fact.get(
                "resolved_canonical_name"
            )
            or fact.get(
                "subject_name"
            ),

            "parameter":
            fact[
                "parameter"
            ],

            "value":
            fact.get(
                "value"
            ),

            "value_text":
            fact.get(
                "value_text"
            ),

            "unit":
            fact.get(
                "unit"
            ),

            "observed_date":
            fact.get(
                "observed_date"
            ),

            "period_year":
            fact.get(
                "period_year"
            ),

            "comparator":
            fact.get(
                "comparator"
            ),

            "source_name":
            fact[
                "source_name"
            ],

            "source_url":
            fact[
                "source_url"
            ],

            "snapshot_sha256":
            snapshot_sha256,

            "first_seen_at":
            now,

            "last_seen_at":
            now,

            "status":
            status,

            "version":
            version,

            "supersedes":
            None,

            "superseded_by":
            None,

            "history":
            [],
        }
