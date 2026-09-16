from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.parse
import urllib.request

from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

from src.sources.temporal_window import clamp_to_current_window


KAZHYDROMET_DAILY_URL = (
    "https://www.kazhydromet.kz/ru/gidrologiya/"
    "konsultativnyy-prognoz-pogody-na-sezon"
)


DATE_RE = re.compile(
    r"\b("
    r"\d{2}\.\d{2}\.\d{4}"
    r")\b"
)


SUPPORTED_EXTENSIONS = {
    ".pdf",
    ".xlsx",
    ".xls",
    ".csv",
    ".json",
    ".xml",
    ".txt",
}


@dataclass
class BackfillAsset:
    source: str
    publication_date: str
    url: str

    filename: str | None = None

    status: str = "DISCOVERED"

    sha256: str | None = None
    local_path: str | None = None

    generic_asset_id: str | None = None

    error: str | None = None


@dataclass
class BackfillResult:
    source: str

    from_date: str
    to_date: str

    apply: bool

    discovered: int = 0
    selected: int = 0

    already_known: int = 0

    downloaded: int = 0
    reused_content: int = 0

    ingested: int = 0
    parsed: int = 0

    failed: int = 0

    items: list[BackfillAsset] = field(
        default_factory=list
    )


def _parse_iso_date(
    value: str,
) -> date:

    return datetime.strptime(
        value,
        "%Y-%m-%d",
    ).date()


def _parse_display_date(
    value: str,
) -> date:

    return datetime.strptime(
        value,
        "%d.%m.%Y",
    ).date()


def _now_iso() -> str:
    return datetime.now(
        timezone.utc
    ).isoformat()


def _fetch(
    url: str,
    *,
    timeout: int = 30,
) -> bytes:

    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "HydroDataPlatform/14.5 "
                "(historical public-data backfill)"
            ),
            "Accept": (
                "text/html,application/xhtml+xml,"
                "application/pdf,*/*;q=0.8"
            ),
        },
    )

    with urllib.request.urlopen(
        request,
        timeout=timeout,
    ) as response:
        return response.read()


def _extract_links(
    html: str,
    base_url: str,
) -> list[tuple[str, str]]:

    """
    Lightweight HTML link extraction.

    Returns:
        [(anchor_text, absolute_url), ...]
    """

    pattern = re.compile(
        r"""<a\b[^>]*href=["']([^"']+)["'][^>]*>(.*?)</a>""",
        flags=(
            re.IGNORECASE
            | re.DOTALL
        ),
    )

    rows = []

    for href, body in pattern.findall(
        html
    ):
        text = re.sub(
            r"<[^>]+>",
            " ",
            body,
        )

        text = re.sub(
            r"\s+",
            " ",
            text,
        ).strip()

        absolute = urllib.parse.urljoin(
            base_url,
            href,
        )

        rows.append(
            (
                text,
                absolute,
            )
        )

    return rows


def _kazhydromet_year_url(year: int) -> str:
    return (
        KAZHYDROMET_DAILY_URL.rstrip("/")
        + f"/{year}"
    )


def _extract_dated_links_from_html(
    html: str,
    base_url: str,
) -> list[tuple[str, str]]:
    """
    Extract unique historical Kazhydromet assets.

    Date priority:
      1. date embedded in URL / filename;
      2. date in anchor text;
      3. nearby HTML as last-resort fallback.

    Each absolute URL may appear only once.
    """

    results: list[tuple[str, str]] = []
    seen_urls: set[str] = set()

    anchor_re = re.compile(
        r"""<a\b[^>]*href=["']([^"']+)["'][^>]*>(.*?)</a>""",
        flags=re.IGNORECASE | re.DOTALL,
    )

    url_date_re = re.compile(
        r"(?<!\d)"
        r"(\d{2})[-_.](\d{2})[-_.](\d{4})"
        r"(?!\d)"
    )

    anchors = list(anchor_re.finditer(html))

    for match in anchors:
        href = match.group(1)

        absolute_url = urllib.parse.urljoin(
            base_url,
            href,
        )

        # Fragments do not identify different downloadable files.
        parsed_url = urllib.parse.urlsplit(
            absolute_url
        )

        absolute_url = urllib.parse.urlunsplit(
            (
                parsed_url.scheme,
                parsed_url.netloc,
                parsed_url.path,
                parsed_url.query,
                "",
            )
        )

        if absolute_url in seen_urls:
            continue

        parsed = urllib.parse.urlparse(
            absolute_url
        )

        decoded_url = urllib.parse.unquote(
            absolute_url
        )

        path_lower = parsed.path.lower()

        is_supported_file = any(
            path_lower.endswith(ext)
            for ext in SUPPORTED_EXTENSIONS
        )

        is_calendar_asset = (
            "/uploads/files_calendar/"
            in path_lower
        )

        if not (
            is_supported_file
            or is_calendar_asset
        ):
            continue

        publication_date = None

        # -------------------------------------------------
        # 1. BEST SOURCE: date encoded directly in filename
        # -------------------------------------------------
        url_match = url_date_re.search(
            decoded_url
        )

        if url_match:
            day, month, year = (
                url_match.groups()
            )

            try:
                publication_date = date(
                    int(year),
                    int(month),
                    int(day),
                )

            except ValueError:
                publication_date = None

        # -------------------------------------------------
        # 2. Anchor text
        # -------------------------------------------------
        if publication_date is None:
            anchor_text = re.sub(
                r"<[^>]+>",
                " ",
                match.group(2),
            )

            anchor_text = re.sub(
                r"\s+",
                " ",
                anchor_text,
            ).strip()

            dates = DATE_RE.findall(
                anchor_text
            )

            for value in dates:
                try:
                    publication_date = (
                        _parse_display_date(
                            value
                        )
                    )
                    break

                except ValueError:
                    continue

        # -------------------------------------------------
        # 3. Nearby HTML only as final fallback.
        # Use a much smaller window than V14.5A.1.
        # -------------------------------------------------
        if publication_date is None:
            start = max(
                0,
                match.start() - 180,
            )

            end = min(
                len(html),
                match.end() + 80,
            )

            surrounding = html[
                start:end
            ]

            dates = DATE_RE.findall(
                surrounding
            )

            # Prefer nearest date before the link.
            before = html[
                start:match.start()
            ]

            before_dates = (
                DATE_RE.findall(
                    before
                )
            )

            candidates = (
                before_dates[-1:]
                if before_dates
                else dates[:1]
            )

            for value in candidates:
                try:
                    publication_date = (
                        _parse_display_date(
                            value
                        )
                    )
                    break

                except ValueError:
                    continue

        if publication_date is None:
            continue

        seen_urls.add(
            absolute_url
        )

        results.append(
            (
                publication_date.isoformat(),
                absolute_url,
            )
        )

    return results

def discover_kazhydromet_daily(
    *,
    from_date: date,
    to_date: date,
) -> list[BackfillAsset]:
    """
    Discover historical Kazhydromet daily hydrological bulletins
    from year-specific archive pages.

    Example archive pages:
        .../konsultativnyy-prognoz-pogody-na-sezon/2025
        .../konsultativnyy-prognoz-pogody-na-sezon/2026
    """

    items: list[BackfillAsset] = []
    seen: set[tuple[str, str]] = set()

    for year in range(
        from_date.year,
        to_date.year + 1,
    ):
        year_url = (
            _kazhydromet_year_url(
                year
            )
        )

        try:
            raw = _fetch(
                year_url,
                timeout=30,
            )

        except Exception as exc:
            print(
                "[BACKFILL_SOURCE_UNAVAILABLE] "
                f"{year_url}: "
                f"{type(exc).__name__}: {exc}"
            )
            continue

        html = raw.decode(
            "utf-8",
            errors="replace",
        )

        discovered_links = (
            _extract_dated_links_from_html(
                html,
                year_url,
            )
        )

        for (
            publication_date_text,
            url,
        ) in discovered_links:

            try:
                publication_date = (
                    _parse_iso_date(
                        publication_date_text
                    )
                )

            except ValueError:
                continue

            if not (
                from_date
                <= publication_date
                <= to_date
            ):
                continue

            key = (
                publication_date.isoformat(),
                url,
            )

            if key in seen:
                continue

            seen.add(key)

            parsed = urllib.parse.urlparse(
                url
            )

            filename = (
                Path(
                    urllib.parse.unquote(
                        parsed.path
                    )
                ).name
                or None
            )

            items.append(
                BackfillAsset(
                    source="kazhydromet",
                    publication_date=(
                        publication_date.isoformat()
                    ),
                    url=url,
                    filename=filename,
                )
            )

    items.sort(
        key=lambda row: (
            row.publication_date,
            row.url,
        )
    )

    return items

def _state_path() -> Path:
    return Path(
        "storage/backfill/state.json"
    )


def _load_state() -> dict:
    path = _state_path()

    if not path.exists():
        return {
            "version": "V14.5A",
            "assets": {},
        }

    try:
        data = json.loads(
            path.read_text(
                encoding="utf-8"
            )
        )

        if not isinstance(
            data.get("assets"),
            dict,
        ):
            data["assets"] = {}

        return data

    except Exception:
        return {
            "version": "V14.5A",
            "assets": {},
        }


def _save_state(
    state: dict,
) -> None:

    path = _state_path()

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    path.write_text(
        json.dumps(
            state,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def _stable_key(
    item: BackfillAsset,
) -> str:

    payload = (
        item.source
        + "|"
        + item.publication_date
        + "|"
        + item.url
    )

    return hashlib.sha256(
        payload.encode(
            "utf-8"
        )
    ).hexdigest()


def _bronze_path(
    *,
    sha256: str,
    filename: str,
) -> Path:

    safe_filename = (
        Path(filename).name
        or "asset.bin"
    )

    return (
        Path(
            "storage/bronze/backfill"
        )
        / sha256[:2]
        / sha256
        / safe_filename
    )


def _download_asset(
    item: BackfillAsset,
) -> tuple[
    str,
    Path,
    bool,
]:

    raw = _fetch(
        item.url,
        timeout=45,
    )

    sha256 = hashlib.sha256(
        raw
    ).hexdigest()

    parsed = urllib.parse.urlparse(
        item.url
    )

    filename = (
        item.filename
        or Path(
            parsed.path
        ).name
        or (
            item.publication_date
            + ".bin"
        )
    )

    target = _bronze_path(
        sha256=sha256,
        filename=filename,
    )

    existed = target.exists()

    if not existed:
        target.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        target.write_bytes(
            raw
        )

    return (
        sha256,
        target,
        existed,
    )


def _resolve_ingestion_service():
    """
    Keep this bridge tolerant of the existing project
    module layout.
    """

    from src.ingestion.service import (
        IngestionService,
    )

    return IngestionService()


def _resolve_auto_origin():
    from src.core.enums import (
        SourceOrigin,
    )

    return SourceOrigin.AUTO_DOWNLOAD


def _ingest_and_parse(
    item: BackfillAsset,
    local_path: Path,
    sha256: str,
) -> tuple[str, str]:

    ingestion = (
        _resolve_ingestion_service()
    )

    origin = _resolve_auto_origin()

    asset = ingestion.ingest_local_file(
        str(local_path),
        source_origin=origin,
        source_name=item.source,
        source_url=item.url,
        publication_date=_parse_iso_date(
            item.publication_date
        ),
        extra_metadata={
            "historical_backfill": True,
            "backfill_version": "V14.5D",
            "publication_date": (
                item.publication_date
            ),
            "remote_sha256": sha256,
        },
    )

    (
        document,
        inspection,
        extracted_path,
    ) = ingestion.parse_asset(
        asset
    )

    return (
        asset.asset_id,
        str(extracted_path),
    )


def run_backfill(
    *,
    source: str,
    from_date: str,
    to_date: str,
    apply: bool = False,
    max_items: int | None = None,
) -> BackfillResult:

    start = _parse_iso_date(
        from_date
    )

    end = _parse_iso_date(
        to_date
    )

    start, end = clamp_to_current_window(start, end)

    if end < start:
        raise ValueError(
            "to-date must be >= from-date"
        )

    if source != "kazhydromet":
        raise ValueError(
            "V14.5A currently supports "
            "only source=kazhydromet."
        )

    discovered = (
        discover_kazhydromet_daily(
            from_date=start,
            to_date=end,
        )
    )

    result = BackfillResult(
        source=source,
        from_date=start.isoformat(),
        to_date=end.isoformat(),
        apply=apply,
        discovered=len(
            discovered
        ),
    )

    state = _load_state()

    selected = discovered

    if (
        max_items is not None
        and max_items >= 0
    ):
        selected = selected[
            :max_items
        ]

    result.selected = len(
        selected
    )

    for item in selected:

        key = _stable_key(
            item
        )

        existing = state[
            "assets"
        ].get(
            key
        )

        parsed_checkpoint_done = (
            isinstance(existing, dict)
            and isinstance(existing.get("checkpoints"), dict)
            and isinstance(existing["checkpoints"].get("parsed"), dict)
            and str(existing["checkpoints"]["parsed"].get("status") or "").upper()
            in {"DONE", "SKIPPED"}
        )

        if (
            existing
            and (
                existing.get("status") in {
                    "PARSED",
                    "INGESTED",
                    "OCR_DONE",
                    "CANDIDATES_BUILT",
                    "VALIDATED",
                    "CANONICAL",
                    "DWH_PROJECTED",
                    "COMPLETE",
                }
                or parsed_checkpoint_done
            )
        ):
            item.status = (
                "ALREADY_KNOWN"
            )

            item.sha256 = (
                existing.get(
                    "sha256"
                )
            )

            item.local_path = (
                existing.get(
                    "local_path"
                )
            )

            item.generic_asset_id = (
                existing.get(
                    "generic_asset_id"
                )
            )

            result.already_known += 1

            result.items.append(
                item
            )

            continue

        if not apply:
            item.status = "PLANNED"

            result.items.append(
                item
            )

            continue

        try:
            (
                sha256,
                local_path,
                existed,
            ) = _download_asset(
                item
            )

            item.sha256 = sha256

            item.local_path = str(
                local_path
            )

            if existed:
                result.reused_content += 1

            else:
                result.downloaded += 1

            item.status = "DOWNLOADED"

            (
                generic_asset_id,
                extracted_path,
            ) = _ingest_and_parse(
                item,
                local_path,
                sha256,
            )

            item.generic_asset_id = (
                generic_asset_id
            )

            item.status = "PARSED"

            result.ingested += 1
            result.parsed += 1

            state[
                "assets"
            ][key] = {
                "source": item.source,
                "publication_date": (
                    item.publication_date
                ),
                "url": item.url,
                "sha256": sha256,
                "local_path": str(
                    local_path
                ),
                "generic_asset_id": (
                    generic_asset_id
                ),
                "extracted_path": (
                    extracted_path
                ),
                "status": "PARSED",
                "updated_at": (
                    _now_iso()
                ),
            }

            _save_state(
                state
            )

            # Polite rate between historical assets.
            time.sleep(0.35)

        except Exception as exc:
            item.status = "FAILED"

            item.error = (
                f"{type(exc).__name__}: "
                f"{exc}"
            )

            result.failed += 1

        result.items.append(
            item
        )

    return result
