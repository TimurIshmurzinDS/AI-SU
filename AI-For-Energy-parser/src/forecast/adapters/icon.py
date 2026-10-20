from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

from src.forecast.models import ForecastAsset, ForecastRunManifest
from src.forecast.registry import expected_lead_hours, load_model_registry

from .base import OfficialForecastAdapter, stable_asset_id


_PATH_RE = re.compile(
    r'(?P<path>\d{2}/[^"<>]*?icon_global_[^"<>]*?_(?P<datehour>\d{10})_'
    r'(?P<lead>\d{3})_[^"<>]*?\.grib2\.bz2)'
)


class IconAdapter(OfficialForecastAdapter):
    model_id = "icon"
    index_url = "https://opendata.dwd.de/weather/nwp/icon/grib/"
    allowed_hosts = frozenset({"opendata.dwd.de"})

    def discover_runs(self, now: datetime) -> list[ForecastRunManifest]:
        grouped: dict[datetime, dict[int, str]] = {}
        for match in _PATH_RE.finditer(self._index_text()):
            run_time = datetime.strptime(match.group("datehour"), "%Y%m%d%H").replace(tzinfo=UTC)
            lead = int(match.group("lead"))
            grouped.setdefault(run_time, {}).setdefault(lead, match.group("path"))
        model = load_model_registry()[self.model_id]
        manifests: list[ForecastRunManifest] = []
        for run_time, paths in sorted(grouped.items(), reverse=True):
            leads = tuple(sorted(paths))
            expected = expected_lead_hours(self.model_id, run_time.hour)
            run_id = f"icon-{run_time:%Y%m%dT%HZ}"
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
                    gaps=tuple(lead for lead in expected if lead <= leads[-1] and lead not in paths),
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
                source_url=f"https://opendata.dwd.de/weather/nwp/icon/grib/{path}",
                source_units=variable_map[variable_id].units,
                metadata=(("clip_bbox", tuple(bbox)), ("requires_local_clip", True)),
            )
            for lead, path in sorted(paths.items())
            for variable_id in variables
        ]
