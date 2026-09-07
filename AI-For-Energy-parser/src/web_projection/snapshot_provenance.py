from __future__ import annotations

import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

NAMESPACE = uuid.UUID("6e6e1ac4-8b42-4c41-9a20-8d0ba8a7a9bf")


def normalize_document_url(url: str) -> str:
    raw = str(url or "").strip()
    if not raw:
        return ""
    parts = urlsplit(raw)
    query = urlencode(
        sorted(parse_qsl(parts.query, keep_blank_values=True)),
        doseq=True,
    )
    return urlunsplit(
        (
            parts.scheme.lower(),
            parts.netloc.lower(),
            (
                "/"
                if (
                    parts.path or "/"
                ) == "/"
                else (
                    parts.path or "/"
                ).rstrip("/")
            ),
            query,
            "",
        )
    )


def snapshot_asset_id(
    source_name: str,
    source_url: str,
    raw_sha256: str,
) -> str:
    sha = str(raw_sha256 or "").strip().lower()
    if not sha:
        raise ValueError("raw_sha256 is required")
    payload = "|".join(
        [
            "web_snapshot_v13_9b",
            str(source_name or "").strip().casefold(),
            normalize_document_url(source_url),
            sha,
        ]
    )
    return "asset_" + uuid.uuid5(NAMESPACE, payload).hex


def _candidate_dicts(fact: dict[str, Any]):
    yield fact
    metadata = fact.get("metadata")
    if isinstance(metadata, dict):
        yield metadata
        for key in (
            "snapshot",
            "raw_snapshot",
            "bronze_snapshot",
            "provenance",
            "refresh",
        ):
            value = metadata.get(key)
            if isinstance(value, dict):
                yield value


def snapshot_metadata_from_fact(
    fact: dict[str, Any],
) -> dict[str, Any]:
    result = {
        "sha256": None,
        "bronze_path": None,
        "retrieved_at": None,
    }
    for obj in _candidate_dicts(fact):
        if not result["sha256"]:
            for key in (
                "raw_sha256",
                "sha256",
                "content_sha256",
                "bronze_sha256",
            ):
                if obj.get(key):
                    result["sha256"] = str(obj[key]).strip().lower()
                    break
        if not result["bronze_path"]:
            for key in (
                "bronze_path",
                "raw_path",
                "snapshot_path",
                "stored_path",
                "path",
            ):
                if obj.get(key):
                    result["bronze_path"] = str(obj[key])
                    break
        if not result["retrieved_at"]:
            for key in (
                "retrieved_at",
                "fetched_at",
                "snapshot_at",
                "created_at",
            ):
                if obj.get(key):
                    result["retrieved_at"] = str(obj[key])
                    break
    return result


def _iter_dicts(value: Any):
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from _iter_dicts(item)
    elif isinstance(value, list):
        for item in value:
            yield from _iter_dicts(item)


class SnapshotManifestResolver:
    DEFAULT_ROOTS = (
        Path("storage/bronze/web"),
        Path("storage/web_refresh"),
        Path("storage/web"),
    )

    def __init__(self, roots=None):
        self.roots = tuple(
            Path(item)
            for item in (
                roots if roots is not None else self.DEFAULT_ROOTS
            )
        )
        self._cache = {}

    @staticmethod
    def _first(obj, keys):
        for key in keys:
            if obj.get(key):
                return str(obj[key])
        return None

    @staticmethod
    def _score_time(value):
        if not value:
            return ""
        try:
            return datetime.fromisoformat(
                str(value).replace("Z", "+00:00")
            ).isoformat()
        except Exception:
            return str(value)

    def _records_from_file(self, path: Path):
        if path.stat().st_size > 5_000_000:
            return
        text = path.read_text(
            encoding="utf-8",
            errors="replace",
        )
        if path.suffix.lower() == ".jsonl":
            for line in text.splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    value = json.loads(line)
                except Exception:
                    continue
                yield from _iter_dicts(value)
            return
        try:
            value = json.loads(text)
        except Exception:
            return
        yield from _iter_dicts(value)

    def resolve(
        self,
        *,
        source_name: str,
        source_url: str,
    ) -> dict[str, Any]:
        key = (
            str(source_name or "").casefold(),
            normalize_document_url(source_url),
        )
        if key in self._cache:
            return dict(self._cache[key])

        matches = []
        for root in self.roots:
            if not root.exists():
                continue
            for path in root.rglob("*"):
                if (
                    not path.is_file()
                    or path.suffix.lower()
                    not in {".json", ".jsonl"}
                ):
                    continue
                try:
                    records = self._records_from_file(path)
                    if records is None:
                        continue
                    for obj in records:
                        candidate_url = self._first(
                            obj,
                            (
                                "final_url",
                                "source_url",
                                "url",
                                "page_url",
                                "requested_url",
                            ),
                        )
                        if not candidate_url:
                            continue
                        if (
                            normalize_document_url(candidate_url)
                            != key[1]
                        ):
                            continue
                        candidate_source = self._first(
                            obj,
                            (
                                "source_name",
                                "source",
                                "profile",
                                "connector",
                            ),
                        )
                        if (
                            candidate_source
                            and source_name
                            and candidate_source.casefold()
                            != str(source_name).casefold()
                        ):
                            continue
                        meta = snapshot_metadata_from_fact(obj)
                        if meta["sha256"]:
                            matches.append(meta)
                except Exception:
                    continue

        if matches:
            result = max(
                matches,
                key=lambda item: self._score_time(
                    item.get("retrieved_at")
                ),
            )
        else:
            result = {
                "sha256": None,
                "bronze_path": None,
                "retrieved_at": None,
            }

        self._cache[key] = dict(result)
        return dict(result)


_DEFAULT_RESOLVER = SnapshotManifestResolver()


def resolve_snapshot_metadata(
    fact: dict[str, Any],
    *,
    source_name: str,
    source_url: str,
) -> dict[str, Any]:
    direct = snapshot_metadata_from_fact(fact)
    if direct["sha256"]:
        return direct
    return _DEFAULT_RESOLVER.resolve(
        source_name=source_name,
        source_url=source_url,
    )
