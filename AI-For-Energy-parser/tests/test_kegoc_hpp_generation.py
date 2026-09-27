from dataclasses import dataclass
from datetime import datetime, timezone

from src.sources.connectors import kegoc_hpp_generation as subject


def test_specific_karatal_hpp_match_precedes_cascade_match():
    assert subject._target_name('ГЭС-3 ТОО "Каскад Каратальских ГЭС"') == "Каратальская ГЭС-3"


@dataclass
class Asset:
    asset_id: str
    retrieved_at: datetime


def test_select_document_prefers_earliest_duplicate(monkeypatch):
    old = Asset("asset_original", datetime(2026, 8, 26, tzinfo=timezone.utc))
    new = Asset("asset_duplicate", datetime(2026, 9, 7, tzinfo=timezone.utc))
    monkeypatch.setattr(subject, "_kegoc_assets", lambda: iter((new, old)))
    monkeypatch.setattr(subject, "_extract", lambda asset: ([{"asset": asset.asset_id}] * 29, []))

    asset, rows, skipped = subject._select_document()

    assert asset.asset_id == "asset_original"
    assert len(rows) == 29
    assert skipped == []
