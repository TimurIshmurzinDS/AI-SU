from __future__ import annotations

import json

from src.orchestration.full_run import build_plan
from src.web_semantics.service import WebSemanticPreviewService
from src.web_semantics.store import WebSemanticPreviewStore


def test_changed_only_plan_never_fetches_web_snapshots():
    stages = {item.name: item.command for item in build_plan(apply=True, source=None, changed_only=True)}
    assert "--no-snapshots" in stages["web-refresh-project"]
    assert "--offline" in stages["web-relations-canonical"]
    assert "web-assets-run" not in stages


def test_offline_preview_uses_stored_record_without_http(tmp_path, monkeypatch):
    root = tmp_path / "previews"
    source = root / "kegoc"
    source.mkdir(parents=True)
    (source / "20250101.json").write_text(json.dumps({
        "source_name": "kegoc", "source_url": "https://www.kegoc.kz/ru/electric-power/elektroenergetika-kazakhstana/",
        "title": "Cached KEGOC", "entities": [], "facts": [], "relations": [],
    }), encoding="utf-8")
    service = WebSemanticPreviewService()
    service.store = WebSemanticPreviewStore(root)
    monkeypatch.setattr("httpx.Client", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("network call")))
    _, preview, path = service.preview("kegoc", offline=True)
    assert preview.title == "Cached KEGOC"
    assert path is None
