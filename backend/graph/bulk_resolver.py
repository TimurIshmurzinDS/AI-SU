from __future__ import annotations

import re
from typing import Iterable

from backend.graph.resolver import (
    EntityMatch,
    GraphEntityResolver,
)


RDFS_LABEL = (
    "http://www.w3.org/2000/01/rdf-schema#label"
)

RDF_TYPE = (
    "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
)


class BulkGraphEntityResolver:
    """
    High-volume resolver compatible with GraphEntityResolver.

    Workflow:

        prepare(labels)
            -> batch SPARQL queries
            -> local cache

        resolve(label)
            -> O(1) cache lookup

    It is intentionally conservative:
    bulk mode performs exact label matching only.

    Expensive fuzzy/contains lookup is NOT executed for every
    unresolved entity. Unmatched entities are returned as new
    resources and can later be reviewed by a dedicated ambiguity
    resolver.
    """

    def __init__(
        self,
        reader,
        fallback_resolver: GraphEntityResolver | None = None,
        batch_size: int = 250,
    ):
        self.reader = reader

        self.client = getattr(
            reader,
            "client",
            None,
        )

        if self.client is None:
            raise RuntimeError(
                "GraphReader does not expose .client"
            )

        self.fallback_resolver = (
            fallback_resolver
            or GraphEntityResolver(reader)
        )

        self.batch_size = batch_size

        # normalized mention -> EntityMatch
        self.cache: dict[str, EntityMatch] = {}

        # Original values used for diagnostics.
        self.prepared_count = 0
        self.query_count = 0
        self.match_count = 0

    # -----------------------------------------------------------------
    # Public API
    # -----------------------------------------------------------------

    def prepare(
        self,
        mentions: Iterable[str],
    ) -> None:
        """
        Resolve all candidate labels in GraphDB in batches.

        Safe/read-only.
        """

        unique_mentions = []

        seen = set()

        for mention in mentions:

            if mention is None:
                continue

            mention = str(mention).strip()

            if not mention:
                continue

            key = self._cache_key(
                mention
            )

            if key in seen:
                continue

            seen.add(key)

            if key in self.cache:
                continue

            unique_mentions.append(
                mention
            )

        self.prepared_count += len(
            unique_mentions
        )

        print()
        print(
            "Bulk resolver:"
        )

        print(
            "  unique uncached mentions:",
            len(unique_mentions),
        )

        if not unique_mentions:
            return

        # -------------------------------------------------------------
        # Build lookup variants.
        #
        # Example:
        #   "Или"
        # may be normalized by the old resolver into
        #   "ile river"
        #
        # so both forms are sent to GraphDB.
        # -------------------------------------------------------------

        variant_to_originals: dict[
            str,
            set[str],
        ] = {}

        for mention in unique_mentions:

            variants = {
                mention,
            }

            normalized = (
                self._legacy_normalize(
                    mention
                )
            )

            if normalized:
                variants.add(
                    normalized
                )

            for variant in variants:

                normalized_variant = (
                    self._cache_key(
                        variant
                    )
                )

                variant_to_originals.setdefault(
                    normalized_variant,
                    set(),
                ).add(
                    mention
                )

        variants = list(
            variant_to_originals.keys()
        )

        print(
            "  lookup variants:",
            len(variants),
        )

        found_by_variant: dict[
            str,
            dict,
        ] = {}

        # -------------------------------------------------------------
        # Batch exact-label matching
        # -------------------------------------------------------------

        total_batches = (
            len(variants)
            + self.batch_size
            - 1
        ) // self.batch_size

        for batch_index in range(
            0,
            len(variants),
            self.batch_size,
        ):

            batch = variants[
                batch_index:
                batch_index
                + self.batch_size
            ]

            current_number = (
                batch_index
                // self.batch_size
                + 1
            )

            print(
                f"  batch {current_number}"
                f"/{total_batches}",
                f"({len(batch)} labels)",
            )

            bindings = (
                self._query_exact_labels(
                    batch
                )
            )

            self.query_count += 1

            for row in bindings:

                needle = self._binding_value(
                    row,
                    "needle",
                )

                uri = self._binding_value(
                    row,
                    "entity",
                )

                label = self._binding_value(
                    row,
                    "label",
                )

                rdf_type = self._binding_value(
                    row,
                    "type",
                )

                if not needle or not uri:
                    continue

                key = self._cache_key(
                    needle
                )

                # If GraphDB contains several resources with the
                # same label, keep first one for now.
                # SchemaManager / ambiguity policy can handle
                # collisions later.
                found_by_variant.setdefault(
                    key,
                    {
                        "uri": uri,
                        "label": label,
                        "rdf_type": rdf_type,
                    },
                )

        # -------------------------------------------------------------
        # Populate cache for ORIGINAL mentions
        # -------------------------------------------------------------

        matched = 0

        for mention in unique_mentions:

            original_key = (
                self._cache_key(
                    mention
                )
            )

            possible_keys = [
                original_key,
            ]

            normalized = (
                self._legacy_normalize(
                    mention
                )
            )

            if normalized:
                possible_keys.append(
                    self._cache_key(
                        normalized
                    )
                )

            result = None

            for key in possible_keys:

                if key in found_by_variant:
                    result = (
                        found_by_variant[
                            key
                        ]
                    )
                    break

            if result is not None:

                self.cache[
                    original_key
                ] = EntityMatch(
                    matched=True,
                    mention=mention,
                    uri=result["uri"],
                    label=(
                        result["label"]
                        or mention
                    ),
                    rdf_type=result[
                        "rdf_type"
                    ],
                    score=1.0,
                    method="bulk_exact_label",
                )

                matched += 1

            else:

                self.cache[
                    original_key
                ] = EntityMatch(
                    matched=False,
                    mention=mention,
                    uri=None,
                    label=None,
                    rdf_type=None,
                    score=0.0,
                    method="bulk_unresolved",
                )

        self.match_count += matched

        print(
            "  matched existing:",
            matched,
        )

        print(
            "  unresolved/new:",
            len(unique_mentions)
            - matched,
        )

        print(
            "  SPARQL requests:",
            total_batches,
        )

    def resolve(
        self,
        mention: str,
    ) -> EntityMatch:
        """
        Compatible replacement for GraphEntityResolver.resolve().

        After prepare(), this is only a dictionary lookup.
        """

        if mention is None:
            return EntityMatch(
                matched=False,
                mention="",
                uri=None,
                label=None,
                rdf_type=None,
                score=0.0,
                method="bulk_empty",
            )

        mention = str(
            mention
        ).strip()

        key = self._cache_key(
            mention
        )

        cached = self.cache.get(
            key
        )

        if cached is not None:
            return cached

        # Important:
        #
        # We DO NOT silently call the old resolver here,
        # because that would bring back tens of thousands
        # of HTTP requests.
        #
        # One missed prepare() should therefore be visible.
        return EntityMatch(
            matched=False,
            mention=mention,
            uri=None,
            label=None,
            rdf_type=None,
            score=0.0,
            method="bulk_not_prepared",
        )

    def stats(
        self,
    ) -> dict:
        return {
            "prepared_count": (
                self.prepared_count
            ),
            "cache_size": len(
                self.cache
            ),
            "query_count": (
                self.query_count
            ),
            "match_count": (
                self.match_count
            ),
        }

    # -----------------------------------------------------------------
    # GraphDB
    # -----------------------------------------------------------------

    def _query_exact_labels(
        self,
        normalized_labels: list[str],
    ):
        if not normalized_labels:
            return []

        values = "\n".join(
            self._sparql_string(
                value
            )
            for value in normalized_labels
        )

        sparql = f"""
SELECT ?needle ?entity ?label ?type
WHERE {{
    VALUES ?needle {{
        {values}
    }}

    ?entity <{RDFS_LABEL}> ?label .

    FILTER(
        LCASE(STR(?label))
        =
        LCASE(STR(?needle))
    )

    OPTIONAL {{
        ?entity <{RDF_TYPE}> ?type .
    }}
}}
"""

        return self.client.query(
            sparql
        )

    # -----------------------------------------------------------------
    # Helpers
    # -----------------------------------------------------------------

    @staticmethod
    def _binding_value(
        row,
        name: str,
    ):
        value = row.get(
            name
        )

        if value is None:
            return None

        if isinstance(
            value,
            dict,
        ):
            return value.get(
                "value"
            )

        return str(
            value
        )

    @staticmethod
    def _cache_key(
        value: str,
    ) -> str:
        value = str(
            value
        ).strip()

        value = re.sub(
            r"\s+",
            " ",
            value,
        )

        return value.casefold()

    @staticmethod
    def _sparql_string(
        value: str,
    ) -> str:
        value = str(
            value
        )

        value = (
            value
            .replace(
                "\\",
                "\\\\",
            )
            .replace(
                '"',
                '\\"',
            )
            .replace(
                "\n",
                "\\n",
            )
            .replace(
                "\r",
                "\\r",
            )
        )

        return f'"{value}"'

    def _legacy_normalize(
        self,
        mention: str,
    ) -> str:
        """
        Reuse normalization/alias logic from the existing
        GraphEntityResolver when possible.

        We support several likely method names without requiring
        changes to the old resolver.
        """

        candidates = (
            "normalize",
            "_normalize",
            "normalize_mention",
            "_normalize_mention",
        )

        for name in candidates:

            method = getattr(
                self.fallback_resolver,
                name,
                None,
            )

            if not callable(
                method
            ):
                continue

            try:
                result = method(
                    mention
                )

            except Exception:
                continue

            if isinstance(
                result,
                str,
            ):
                result = (
                    result.strip()
                )

                if result:
                    return result

        return mention
