from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from src.forecast.models import ForecastAsset, ForecastRunManifest
from src.forecast.registry import expected_lead_hours, load_model_registry

from .base import OfficialForecastAdapter, stable_asset_id


_PATH_RE = re.compile(
    r"(?P<path>(?P<date>\d{8})/(?P<cycle>\d{2})z/(?P<model>ifs|aifs-single)/"
    r"[^\"]*?-(?P<lead>\d+)h-[^\"]*?\.grib2)"
)

_ECMWF_SHORT_NAMES = {
    "wind_10m": ("10u", "10v"),
    "wind_pressure": ("u", "v"),
    "precipitation_rate": ("tprate",),
    "precipitation_accumulation": ("tp",),
    "air_temperature_2m": ("2t",),
    "soil_temperature": ("sot",),
    "cloud_total": ("tcc",),
    "cloud_low": ("lcc",),
    "cloud_mid": ("mcc",),
    "cloud_high": ("hcc",),
    "mean_sea_level_pressure": ("msl",),
    "relative_humidity": ("2r",),
    "snow_depth": ("sd",),
    "snow_accumulation": ("sf",),
    "cape": ("cape",),
    "cyclone_candidates": ("msl", "10u", "10v"),
}


def _directory_entry_path(directory: str, href: str) -> str:
    """Return a path relative to the ECMWF ``/forecasts/`` root."""
    path = href.split("?", 1)[0].split("#", 1)[0].replace("\\", "/")
    path = path.removeprefix("https://data.ecmwf.int/")
    path = path.lstrip("/")
    path = path.removeprefix("forecasts/")
    if re.match(r"^\d{8}/\d{2}z/", path):
        return path
    return f"{directory}{path}"


class EcmwfOpenDataAdapter(OfficialForecastAdapter):
    index_url = "https://data.ecmwf.int/forecasts/"
    mirror_root = "https://storage.googleapis.com/ecmwf-open-data/"
    mirror_api = "https://storage.googleapis.com/storage/v1/b/ecmwf-open-data/o"
    allowed_hosts = frozenset({"data.ecmwf.int", "storage.googleapis.com"})

    def __init__(self, *, model_id: str = "ifs", **kwargs) -> None:
        if model_id not in {"ifs", "aifs"}:
            raise ValueError("ECMWF adapter supports ifs or aifs")
        self.model_id = model_id
        self._asset_base_url = self.index_url
        super().__init__(**kwargs)

    def discover_runs(self, now: datetime) -> list[ForecastRunManifest]:
        paths: list[str] = []
        try:
            payload = json.loads(self._index_text())
            paths = [str(item.get("path", "")) for item in payload.get("files", [])]
        except Exception:
            pass
        wanted_slug = "ifs" if self.model_id == "ifs" else "aifs-single"
        if not paths:
            rounded = now.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
            candidate_hours = (0, 6, 12, 18)
            candidates: list[datetime] = []
            for day_offset in range(0, 2):
                day = rounded - timedelta(days=day_offset)
                for hour in reversed(candidate_hours):
                    candidate = day.replace(hour=hour)
                    if candidate <= rounded:
                        candidates.append(candidate)
            for candidate in sorted(set(candidates), reverse=True)[:6]:
                directory = (
                    f"{candidate:%Y%m%d}/{candidate:%H}z/{wanted_slug}/0p25/oper/"
                )
                try:
                    page = self._request(self.index_url + directory, conditional=True).text
                except Exception:
                    continue
                filenames = re.findall(
                    r'href=["\']([^"\']+?-(\d+)h-oper-fc\.grib2)["\']', page, re.I
                )
                if filenames:
                    paths.extend(
                        _directory_entry_path(directory, filename)
                        for filename, _lead in filenames
                    )
                    break
        if not paths:
            for candidate in sorted(set(candidates), reverse=True)[:6]:
                prefix = (
                    f"{candidate:%Y%m%d}/{candidate:%H}z/{wanted_slug}/0p25/oper/"
                )
                query = urlencode(
                    {
                        "prefix": prefix,
                        "maxResults": 1000,
                        "fields": "items(name),nextPageToken",
                    }
                )
                try:
                    payload = json.loads(self._request(f"{self.mirror_api}?{query}").text)
                except Exception:
                    continue
                names = [
                    str(item.get("name", ""))
                    for item in payload.get("items", [])
                    if str(item.get("name", "")).endswith("-oper-fc.grib2")
                ]
                if names:
                    paths.extend(names)
                    self._asset_base_url = self.mirror_root
                    break
        grouped: dict[datetime, dict[int, str]] = {}
        for path in paths:
            match = _PATH_RE.search(path)
            if not match or match.group("model") != wanted_slug:
                continue
            run_time = datetime.strptime(
                match.group("date") + match.group("cycle"), "%Y%m%d%H"
            ).replace(tzinfo=UTC)
            grouped.setdefault(run_time, {})[int(match.group("lead"))] = match.group("path")
        model = load_model_registry()[self.model_id]
        manifests: list[ForecastRunManifest] = []
        for run_time, run_paths in sorted(grouped.items(), reverse=True):
            leads = tuple(sorted(run_paths))
            expected = expected_lead_hours(self.model_id, run_time.hour)
            run_id = f"{self.model_id}-{run_time:%Y%m%dT%HZ}"
            self._paths_by_run[run_id] = run_paths
            manifests.append(
                ForecastRunManifest(
                    run_id=run_id,
                    model_id=self.model_id,
                    run_time=run_time,
                    discovered_at=now.astimezone(UTC),
                    status="complete" if leads == expected else "partial",
                    lead_hours=leads,
                    variable_ids=tuple(item.variable_id for item in model.variables),
                    available_from=run_time + timedelta(hours=leads[0]),
                    available_to=run_time + timedelta(hours=leads[-1]),
                    gaps=tuple(lead for lead in expected if lead <= leads[-1] and lead not in run_paths),
                    source_url=self.index_url,
                )
            )
        return manifests

    def discover_assets(self, run, variables, bbox):
        self._validate_request(run, variables, bbox)
        paths = self._paths_by_run.get(run.run_id)
        if paths is None:
            raise ValueError("run must be discovered before its assets")
        variable_map = self._model_variables()
        return [
            ForecastAsset(
                asset_id=stable_asset_id(run.run_id, variable_id, lead, bbox),
                run_id=run.run_id,
                model_id=self.model_id,
                variable_id=variable_id,
                level=variable_map[variable_id].levels[0],
                lead_hour=lead,
                valid_time=run.run_time + timedelta(hours=lead),
                source_url=f"{self._asset_base_url}{path}",
                source_units=variable_map[variable_id].units,
                metadata=(
                    ("clip_bbox", tuple(bbox)),
                    ("requires_local_clip", True),
                    ("grib_short_names", _ECMWF_SHORT_NAMES.get(variable_id, (variable_id,))),
                ),
            )
            for lead, path in sorted(paths.items())
            for variable_id in variables
        ]
