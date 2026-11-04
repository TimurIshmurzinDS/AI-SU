from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from src.forecast.models import ForecastAsset, ForecastRunManifest
from src.forecast.registry import expected_lead_hours, load_model_registry

from .base import OfficialForecastAdapter, stable_asset_id


_PATH_RE = re.compile(
    r"(?P<path>gfs\.(?P<date>\d{8})/(?P<cycle>\d{2})/atmos/"
    r"gfs\.t\d{2}z\.pgrb2\.0p25\.f(?P<lead>\d{3}))"
)
_DATE_DIR_RE = re.compile(r'href=["\']gfs\.(?P<date>\d{8})/["\']', re.I)
_FILE_RE = re.compile(r'gfs\.t(?P<cycle>\d{2})z\.pgrb2\.0p25\.f(?P<lead>\d{3})(?!\.)')
_GFS_FIELDS = {
    "air_temperature_2m": ("TMP", "lev_2_m_above_ground", "K", "2_m_above_ground"),
    "wind_10m": ("UGRD,VGRD", "lev_10_m_above_ground", "m s-1", "10_m_above_ground"),
    "precipitation_rate": ("PRATE", "lev_surface", "kg m-2 s-1", "surface"),
    "precipitation_accumulation": ("APCP", "lev_surface", "kg m-2", "surface"),
    "cloud_total": ("TCDC", "lev_entire_atmosphere", "%", "entire_atmosphere"),
    "mean_sea_level_pressure": ("PRMSL", "lev_mean_sea_level", "Pa", "mean_sea_level"),
    "relative_humidity": ("RH", "lev_2_m_above_ground", "%", "2_m_above_ground"),
    "snow_depth": ("SNOD", "lev_surface", "m", "surface"),
    "cape": ("CAPE", "lev_surface", "J kg-1", "surface"),
}
_UNDEFINED_AT_ANALYSIS = frozenset({
    "precipitation_accumulation",
    "snow_accumulation",
})


class GfsAdapter(OfficialForecastAdapter):
    model_id = "gfs"
    index_url = "https://nomads.ncep.noaa.gov/pub/data/nccf/com/gfs/prod/"
    filter_url = "https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_0p25.pl"
    allowed_hosts = frozenset({"nomads.ncep.noaa.gov"})

    def _discover_paths(self) -> dict[datetime, dict[int, str]]:
        index = self._index_text()
        matches: dict[datetime, dict[int, str]] = {}
        for match in _PATH_RE.finditer(index):
            run_time = datetime.strptime(
                match.group("date") + match.group("cycle"), "%Y%m%d%H"
            ).replace(tzinfo=UTC)
            matches.setdefault(run_time, {})[int(match.group("lead"))] = match.group("path")
        if matches:
            return matches

        dates = sorted(set(_DATE_DIR_RE.findall(index)), reverse=True)[:2]
        for date in dates:
            for cycle in (18, 12, 6, 0):
                directory = f"gfs.{date}/{cycle:02d}/atmos/"
                try:
                    page = self._request(self.index_url + directory, conditional=True).text
                except RuntimeError:
                    continue
                leads = sorted({int(item.group("lead")) for item in _FILE_RE.finditer(page)})
                if not leads:
                    continue
                run_time = datetime.strptime(f"{date}{cycle:02d}", "%Y%m%d%H").replace(tzinfo=UTC)
                matches[run_time] = {
                    lead: f"{directory}gfs.t{cycle:02d}z.pgrb2.0p25.f{lead:03d}"
                    for lead in leads
                }
                if len(matches) >= 2:
                    return matches
        return matches

    def discover_runs(self, now: datetime) -> list[ForecastRunManifest]:
        matches = self._discover_paths()
        model = load_model_registry()[self.model_id]
        manifests: list[ForecastRunManifest] = []
        for run_time, paths in sorted(matches.items(), reverse=True):
            if run_time > now.astimezone(UTC) + timedelta(hours=1):
                continue
            leads = tuple(sorted(paths))
            expected = expected_lead_hours(self.model_id, run_time.hour)
            missing_within_discovery = tuple(
                lead for lead in expected if lead <= leads[-1] and lead not in paths
            )
            run_id = f"gfs-{run_time:%Y%m%dT%HZ}"
            self._paths_by_run[run_id] = paths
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
                    gaps=missing_within_discovery,
                    source_url=self.index_url,
                )
            )
        return manifests

    def discover_assets(self, run, variables, bbox):
        self._validate_request(run, variables, bbox)
        paths = self._paths_by_run.get(run.run_id)
        if paths is None:
            raise ValueError("run must be discovered before its assets")
        west, south, east, north = bbox
        assets: list[ForecastAsset] = []
        for lead, path in sorted(paths.items()):
            filename = path.rsplit("/", 1)[-1]
            directory = "/" + path.rsplit("/", 1)[0]
            for variable_id in variables:
                # The GFS f000 analysis has no accumulated interval yet. NOMADS
                # returns an empty 200 response for these filters, so it is not
                # a valid forecast asset and must not be advertised or cached.
                if lead == 0 and variable_id in _UNDEFINED_AT_ANALYSIS:
                    continue
                field, level_filter, units, level = _GFS_FIELDS.get(
                    variable_id,
                    (variable_id.upper(), "lev_surface", self._model_variables()[variable_id].units, self._model_variables()[variable_id].levels[0]),
                )
                query = {
                    "file": filename,
                    "dir": directory,
                    "leftlon": west,
                    "rightlon": east,
                    "bottomlat": south,
                    "toplat": north,
                    level_filter: "on",
                }
                for name in field.split(","):
                    query[f"var_{name}"] = "on"
                source_url = f"{self.filter_url}?{urlencode(query)}"
                assets.append(
                    ForecastAsset(
                        asset_id=stable_asset_id(run.run_id, variable_id, lead, bbox),
                        run_id=run.run_id,
                        model_id=self.model_id,
                        variable_id=variable_id,
                        level=level,
                        lead_hour=lead,
                        valid_time=run.run_time + timedelta(hours=lead),
                        source_url=source_url,
                        source_units=units,
                        metadata=(("bbox", tuple(bbox)), ("provider_path", path)),
                    )
                )
        return assets
