from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Protocol
from urllib.parse import urlparse

import httpx

from src.forecast.models import ForecastAsset, ForecastRunManifest
from src.forecast.registry import load_model_registry


@dataclass(frozen=True, slots=True)
class TransportResponse:
    status_code: int
    content: bytes
    headers: dict[str, str]

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")


Transport = Callable[[str, str, dict[str, str]], TransportResponse]


class ForecastAdapter(Protocol):
    def discover_runs(self, now: datetime) -> list[ForecastRunManifest]: ...

    def discover_assets(
        self,
        run: ForecastRunManifest,
        variables: tuple[str, ...],
        bbox: tuple[float, float, float, float],
    ) -> list[ForecastAsset]: ...

    def acquire(self, asset: ForecastAsset, destination: str | Path) -> Path: ...


class OfficialForecastAdapter:
    """Shared safe HTTP boundary; provider naming stays in concrete adapters."""

    model_id: str
    index_url: str
    allowed_hosts: frozenset[str]

    def __init__(
        self,
        *,
        transport: Transport | None = None,
        timeout_seconds: float = 60.0,
        retries: int = 2,
        max_concurrency: int = 4,
    ) -> None:
        self.timeout_seconds = max(1.0, float(timeout_seconds))
        self.retries = max(0, min(int(retries), 5))
        self.max_concurrency = max(1, min(int(max_concurrency), 8))
        self._transport = transport or self._httpx_transport
        self._etag_by_url: dict[str, str] = {}
        self._body_by_url: dict[str, bytes] = {}
        self._paths_by_run: dict[str, dict[int, str]] = {}

    def _httpx_transport(
        self, method: str, url: str, headers: dict[str, str]
    ) -> TransportResponse:
        response = httpx.request(
            method,
            url,
            headers=headers,
            timeout=self.timeout_seconds,
            follow_redirects=True,
        )
        return TransportResponse(
            status_code=response.status_code,
            content=response.content,
            headers={key.lower(): value for key, value in response.headers.items()},
        )

    def _assert_allowed_url(self, url: str) -> None:
        parsed = urlparse(url)
        if parsed.scheme != "https" or (parsed.hostname or "").lower() not in self.allowed_hosts:
            raise ValueError(f"forecast URL is not allowlisted: {url}")

    def _request(self, url: str, *, conditional: bool = False) -> TransportResponse:
        self._assert_allowed_url(url)
        headers = {"User-Agent": "AI-SU/forecast-contract"}
        if conditional and url in self._etag_by_url:
            headers["If-None-Match"] = self._etag_by_url[url]
        last: TransportResponse | None = None
        last_transport_error: httpx.TransportError | None = None
        for _attempt in range(self.retries + 1):
            try:
                response = self._transport("GET", url, headers)
            except httpx.TransportError as exc:
                last_transport_error = exc
                continue
            last = response
            if response.status_code == 304 and url in self._body_by_url:
                return TransportResponse(200, self._body_by_url[url], response.headers)
            if response.status_code < 500:
                break
        if last is None and last_transport_error is not None:
            raise RuntimeError(
                "forecast source request failed after bounded retries"
            ) from last_transport_error
        assert last is not None
        if last.status_code != 200:
            raise RuntimeError(f"forecast source returned HTTP {last.status_code}")
        etag = last.headers.get("etag") or last.headers.get("ETag")
        if etag:
            self._etag_by_url[url] = etag
        self._body_by_url[url] = last.content
        return last

    def _index_text(self) -> str:
        return self._request(self.index_url, conditional=True).text

    def _model_variables(self) -> dict[str, object]:
        model = load_model_registry()[self.model_id]
        return {variable.variable_id: variable for variable in model.variables}

    def _validate_request(
        self,
        run: ForecastRunManifest,
        variables: tuple[str, ...],
        bbox: tuple[float, float, float, float],
    ) -> None:
        if run.model_id != self.model_id:
            raise ValueError(f"run {run.run_id} does not belong to {self.model_id}")
        if len(bbox) != 4:
            raise ValueError("forecast bounding box requires west,south,east,north")
        west, south, east, north = (float(value) for value in bbox)
        if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
            raise ValueError("invalid forecast bounding box")
        supported = self._model_variables()
        unknown = sorted(set(variables) - set(supported))
        if unknown:
            raise ValueError(
                f"forecast variable is not available for {self.model_id}: {', '.join(unknown)}"
            )
        if not variables:
            raise ValueError("at least one forecast variable is required")

    def acquire(self, asset: ForecastAsset, destination: str | Path) -> Path:
        if asset.model_id != self.model_id:
            raise ValueError(f"asset does not belong to {self.model_id}")
        self._assert_allowed_url(asset.source_url)
        response = self._request(asset.source_url)
        if not response.content:
            raise RuntimeError(f"forecast source returned an empty payload for {asset.asset_id}")
        digest = hashlib.sha256(response.content).hexdigest()
        if asset.checksum and digest.lower() != asset.checksum.lower():
            raise ValueError(f"checksum mismatch for {asset.asset_id}")
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(f"{target.name}.part")
        partial.write_bytes(response.content)
        partial.replace(target)
        target.with_name(f"{target.name}.sha256").write_text(
            f"{digest}  {target.name}\n", encoding="ascii"
        )
        return target


def stable_asset_id(*parts: object) -> str:
    material = "|".join(str(part) for part in parts)
    return "forecastasset_" + hashlib.sha256(material.encode("utf-8")).hexdigest()[:32]
