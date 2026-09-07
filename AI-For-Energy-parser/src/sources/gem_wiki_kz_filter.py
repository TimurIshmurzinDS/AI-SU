from __future__ import annotations

import re
from urllib.parse import unquote, urlparse

GEM_WIKI_HOSTS = {"gem.wiki", "www.gem.wiki"}
KZ_CATEGORY = "category:hydroelectric_power_plants_in_kazakhstan"

DENY_TOKENS = (
    "main_page",
    "help:",
    "gem_wiki_style_manual",
    "category:coal",
    "category:gas",
    "category:oil",
    "category:steel",
    "category:fracking",
    "category:global_fossil",
    "/w/public_assets/",
    "/w/resources/",
    "/w/extensions/",
    "/cdn-cgi/",
)


def _norm(value):
    return unquote(str(value or "")).strip().lower()


def is_kazakhstan_hydroplant_resource(*, url, title=None, kind=None):
    parsed = urlparse(str(url or ""))
    host = (parsed.hostname or "").lower()
    if host not in GEM_WIKI_HOSTS:
        return False

    path = _norm(parsed.path)
    title_n = _norm(title)
    kind_n = _norm(kind)
    combined = " ".join((path, title_n))

    if any(token in combined for token in DENY_TOKENS):
        return False

    if kind_n and kind_n not in {"page_snapshot", "page", "html"}:
        return False

    if KZ_CATEGORY in combined:
        return True

    if "hydroelectric_plant" in path or "hydropower_plant" in path:
        return True

    if re.search(r"\bhydroelectric\s+plant\b", title_n):
        return True

    if re.search(r"\bhydropower\s+plant\b", title_n):
        return True

    return False
