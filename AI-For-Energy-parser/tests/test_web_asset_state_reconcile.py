import json

from src.web_assets.reconcile import WebAssetStateReconciler, classify_asset

def test_classify_noise_and_data():
    assert classify_asset({
        "child_url": "https://example.org/favicon/icon.png",
        "filename": "icon.png",
        "extension": ".png",
    })[0] == "IGNORED_NOISE"

    assert classify_asset({
        "child_url": "https://example.org/report.pdf",
        "filename": "report.pdf",
        "extension": ".pdf",
    })[0] == "KEEP"

def test_reconcile_preserves_audit_and_removes_active_noise(tmp_path):
    path = tmp_path / "state.json"
    state = {
        "by_url": {
            "https://example.org/report.pdf": "a1",
            "https://example.org/logo.png": "a2",
        },
        "by_sha256": {
            "pdfhash": "a1",
            "pnghash": "a2",
        },
        "assets": {
            "a1": {
                "asset_id": "a1",
                "child_url": "https://example.org/report.pdf",
                "filename": "report.pdf",
                "extension": ".pdf",
                "status": "PARSED",
                "metadata": {},
            },
            "a2": {
                "asset_id": "a2",
                "child_url": "https://example.org/logo.png",
                "filename": "logo.png",
                "extension": ".png",
                "status": "PARSED",
                "metadata": {},
            },
        },
        "lineage": {},
    }
    path.write_text(json.dumps(state), encoding="utf-8")
    reconciler = WebAssetStateReconciler(path)

    dry = reconciler.reconcile(apply=False)
    assert dry["kept"] == 1
    assert dry["ignored_noise"] == 1
    assert dry["state_written"] is False

    applied = reconciler.reconcile(apply=True)
    assert applied["state_written"] is True
    assert applied["bronze_deleted"] is False

    updated = json.loads(path.read_text(encoding="utf-8"))
    assert "https://example.org/report.pdf" in updated["by_url"]
    assert "https://example.org/logo.png" not in updated["by_url"]
    assert updated["assets"]["a2"]["status"] == "IGNORED_NOISE"
    assert updated["assets"]["a2"]["metadata"]["bronze_preserved"] is True
    assert updated["by_sha256"]["pnghash"] == "a2"
