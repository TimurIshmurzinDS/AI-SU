"""Read-only contract smoke for official weather-model distribution sources."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


ROOT = Path(__file__).resolve().parents[1]
PARSER_ROOT = ROOT / "AI-For-Energy-parser"
if str(PARSER_ROOT) not in sys.path:
    sys.path.insert(0, str(PARSER_ROOT))

from src.forecast.adapters import EcmwfOpenDataAdapter, GfsAdapter, IconAdapter  # noqa: E402
from src.forecast.adapters.base import TransportResponse  # noqa: E402


def _iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def sanitize_url(value: str) -> str:
    parsed = urlsplit(value)
    hostname = parsed.hostname or ""
    netloc = hostname
    if parsed.port:
        netloc += f":{parsed.port}"
    query = urlencode([(key, "<redacted>") for key, _value in parse_qsl(parsed.query)])
    return urlunsplit((parsed.scheme, netloc, parsed.path, query, ""))


def sanitize_report(report: dict[str, Any]) -> dict[str, Any]:
    clean = json.loads(json.dumps(report, default=str))
    for provider in clean.get("providers", []):
        if provider.get("source_url"):
            provider["source_url"] = sanitize_url(str(provider["source_url"]))
    return clean


def run_discovery_smoke(adapters: list[Any], now: datetime) -> dict[str, Any]:
    providers: list[dict[str, Any]] = []
    errors: list[str] = []
    for adapter in adapters:
        model_id = str(adapter.model_id)
        try:
            runs = adapter.discover_runs(now)
            if not runs:
                errors.append(
                    f"{model_id}: no runs discovered (contract drift or source delay)"
                )
                continue
            latest = max(runs, key=lambda item: item.run_time)
            first = latest.run_time + timedelta(hours=latest.lead_hours[0])
            last = latest.run_time + timedelta(hours=latest.lead_hours[-1])
            providers.append(
                {
                    "model_id": model_id,
                    "source_url": latest.source_url or adapter.index_url,
                    "latest_run": latest.run_id,
                    "run_status": latest.status,
                    "lead_count": len(latest.lead_hours),
                    "first_valid_time": _iso(first),
                    "last_valid_time": _iso(last),
                    "variables": list(latest.variable_ids),
                    "gaps": list(latest.gaps),
                }
            )
        except Exception as exc:
            errors.append(f"{model_id}: {type(exc).__name__}: {str(exc)[:180]}")
    return sanitize_report(
        {
            "status": "PASS" if not errors else "FAIL",
            "mode": "DISCOVER_ONLY",
            "checked_at": _iso(now),
            "providers": providers,
            "errors": errors,
        }
    )


def _fixture_adapters() -> list[Any]:
    fixture_root = PARSER_ROOT / "tests" / "fixtures" / "forecast"

    def transport(filename: str):
        body = (fixture_root / filename).read_bytes()

        def fetch(_method: str, _url: str, _headers: dict[str, str]):
            return TransportResponse(200, body, {"etag": '"fixture"'})

        return fetch

    return [
        GfsAdapter(transport=transport("gfs_index.html")),
        EcmwfOpenDataAdapter(model_id="ifs", transport=transport("ecmwf_index.json")),
        EcmwfOpenDataAdapter(model_id="aifs", transport=transport("ecmwf_index.json")),
        IconAdapter(transport=transport("icon_index.html")),
    ]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--discover-only", action="store_true", default=True,
        help="List provider contracts without downloading forecast grids (default).",
    )
    parser.add_argument(
        "--fixture", action="store_true",
        help="Use checked-in provider-format fixtures for CI/offline validation.",
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    adapters = _fixture_adapters() if args.fixture else [
        GfsAdapter(),
        EcmwfOpenDataAdapter(model_id="ifs"),
        EcmwfOpenDataAdapter(model_id="aifs"),
        IconAdapter(),
    ]
    report = run_discovery_smoke(adapters, datetime.now(UTC))
    rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    if report["status"] != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
