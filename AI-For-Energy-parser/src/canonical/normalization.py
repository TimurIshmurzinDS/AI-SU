from __future__ import annotations

import re
import unicodedata

SPACE_RE = re.compile(r"\s+")
DASH_RE = re.compile(r"[‐‑‒–—―]+")
PUNCT_SPACING_RE = re.compile(r"\s*([().,/])\s*")


def canonical_display_name(value: str) -> str:
    text = unicodedata.normalize("NFKC", str(value))
    text = DASH_RE.sub(" - ", text)
    text = SPACE_RE.sub(" ", text).strip()
    return text


def normalized_entity_name(value: str) -> str:
    text = canonical_display_name(value).casefold()
    text = text.replace("ё", "е")
    text = DASH_RE.sub("-", text)
    text = PUNCT_SPACING_RE.sub(r"\1", text)
    text = re.sub(r"[\"'`«»“”„]+", "", text)
    text = SPACE_RE.sub(" ", text).strip()
    return text


def normalized_region(value: str | None) -> str:
    if not value:
        return ""
    return SPACE_RE.sub(" ", str(value).strip().casefold())
