from src.cli import _web_asset_reference_rows


def test_reference_rows_include_meaningful_references():
    source_result = {
        "discovered": [
            {
                "status": "REJECTED",
                "child_url": "https://example.org/download",
                "metadata": {
                    "reference_status": "USER_GATED_DOWNLOAD_WORKFLOW",
                    "reason": "USER_GATED_DOWNLOAD_WORKFLOW",
                    "workflow_type": "GEM_CAPABILITY_TOKEN_DOWNLOAD",
                },
            },
            {
                "status": "REJECTED",
                "child_url": "https://example.org/noise.svg",
                "metadata": {
                    "reason": "PUBLIC_ENDPOINT_NOT_STRICT_DATA_ASSET",
                },
            },
        ]
    }

    rows = _web_asset_reference_rows(source_result)

    assert len(rows) == 1
    assert rows[0]["reference_status"] == "USER_GATED_DOWNLOAD_WORKFLOW"
    assert rows[0]["url"] == "https://example.org/download"


def test_reference_rows_empty_without_reference_status():
    assert _web_asset_reference_rows({
        "discovered": [
            {
                "status": "REJECTED",
                "child_url": "https://example.org/a.png",
                "metadata": {},
            }
        ]
    }) == []
