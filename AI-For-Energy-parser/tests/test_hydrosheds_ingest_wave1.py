from types import SimpleNamespace

import pytest

from src.hydrography.hydrosheds_ingest import source_layer


def asset(name, level=None):
    return SimpleNamespace(
        source_name=name,
        metadata={"discovery_metadata": {"hydrobasins_level": level}},
    )


def test_audited_layer_paths_and_ids():
    assert source_layer(asset("HydroRIVERS"))[1] == "HYRIV_ID"
    assert source_layer(asset("HydroBASINS", 12)) == (
        "hybas_as_lev12_v1c.shp", "HYBAS_ID", 12
    )
    assert source_layer(asset("HydroLAKES")) == (
        "HydroLAKES_polys_v10_shp/HydroLAKES_polys_v10.shp", "Hylak_id", None
    )


def test_unsupported_level_cannot_be_silently_used():
    with pytest.raises(ValueError):
        source_layer(asset("HydroBASINS", 4))
