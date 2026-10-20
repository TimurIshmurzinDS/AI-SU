"""Source-specific adapters for official forecast distribution channels."""

from .ecmwf import EcmwfOpenDataAdapter
from .gfs import GfsAdapter
from .icon import IconAdapter

__all__ = ["EcmwfOpenDataAdapter", "GfsAdapter", "IconAdapter"]
