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


def normalized_hydrological_station_name(value: str) -> str:
    """Normalize registry and bulletin spellings without using fuzzy matching."""
    text = normalized_entity_name(value)
    text = re.sub(r"^(?:р(?:ека)?|оз(?:еро)?)\.?\s*", "", text)
    text = re.sub(r"\bв\s+(?=\d+(?:[.,]\d+)?\s*км\b)", "", text)
    text = re.sub(
        r"\b(?:с|г|п|пос|аул|уроч|ст|ж\.?-?д|д\.?\s*о)\.?\s*",
        "",
        text,
    )
    text = re.sub(r"[^0-9a-zа-яёәіңғүұқөһ]+", "", text, flags=re.IGNORECASE)
    return text
