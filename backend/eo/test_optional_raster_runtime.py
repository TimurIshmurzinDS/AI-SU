from __future__ import annotations

import builtins
from pathlib import Path

import pytest

from backend.eo.imports import inspect_raster


def test_missing_rasterio_is_reported_at_eo_operation_boundary(monkeypatch):
    real_import = builtins.__import__

    def import_without_rasterio(name, *args, **kwargs):
        if name == "rasterio" or name.startswith("rasterio."):
            raise ModuleNotFoundError("No module named 'rasterio'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", import_without_rasterio)

    with pytest.raises(RuntimeError, match="^EO_RASTER_RUNTIME_UNAVAILABLE$"):
        inspect_raster(Path("not-opened.tif"))
