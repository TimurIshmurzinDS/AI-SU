"""Reviewed source identities that must survive deterministic reloads.

These mappings are deliberately keyed by stable HydroPosts water-object code.
They are not fuzzy name matches and must only be extended after source review.
"""
from __future__ import annotations

from typing import Final


HYDROPOST_WATER_OBJECT_CANONICAL_IDS: Final[dict[int, str]] = {
    # HydroPosts ``Аксу`` and the curated Aksu River share the GeoNames
    # identity 1526270 and the same Ile-Balkhash feeder identity.
    113201894: "ent_799af1161b6455369bd5e5c666e896c0",
    # Reviewed registry spelling variants of the curated basin rivers.
    113201797: "ent_a7be38222b3a505688294ae52628145d",
    113200060: "ent_4a9b98e9e27f5e8aa8df7365dcff98b8",
}
