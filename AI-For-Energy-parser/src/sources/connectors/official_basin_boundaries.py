"""Connector for reviewed geometry derived from MWRI Order No. 1-OD."""

from src.hydrography.kazakhstan import (
    BoundaryPublication,
    parse_official_basin_boundaries,
)


def parse(asset) -> BoundaryPublication:
    return parse_official_basin_boundaries(asset)
