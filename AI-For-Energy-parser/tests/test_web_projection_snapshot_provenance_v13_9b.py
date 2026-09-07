import json

from src.web_projection.snapshot_provenance import (
    SnapshotManifestResolver,
    normalize_document_url,
    snapshot_asset_id,
    snapshot_metadata_from_fact,
)


def test_snapshot_identity_same_snapshot_is_stable():
    a = snapshot_asset_id(
        "kegoc",
        "HTTPS://Example.org/a?b=2&a=1#fragment",
        "A" * 64,
    )
    b = snapshot_asset_id(
        "KEGOC",
        "https://example.org/a?a=1&b=2",
        "a" * 64,
    )
    assert a == b


def test_snapshot_identity_changed_sha_changes_document():
    assert snapshot_asset_id(
        "kegoc",
        "https://example.org/a",
        "1" * 64,
    ) != snapshot_asset_id(
        "kegoc",
        "https://example.org/a",
        "2" * 64,
    )


def test_snapshot_metadata_from_nested_fact():
    value = snapshot_metadata_from_fact(
        {
            "metadata": {
                "snapshot": {
                    "raw_sha256": "ABC",
                    "bronze_path": "storage/bronze/web/a.html",
                    "retrieved_at": "2026-08-24T10:00:00+00:00",
                }
            }
        }
    )
    assert value["sha256"] == "abc"
    assert value["bronze_path"].endswith("a.html")


def test_manifest_resolver_is_read_only(tmp_path):
    root = tmp_path / "web"
    root.mkdir()
    manifest = root / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "source_name": "kegoc",
                "final_url": "https://example.org/page",
                "raw_sha256": "f" * 64,
                "bronze_path": "storage/bronze/web/kegoc/f.html",
                "retrieved_at": "2026-08-24T10:00:00+00:00",
            }
        ),
        encoding="utf-8",
    )
    before = manifest.read_bytes()
    value = SnapshotManifestResolver(
        roots=[root]
    ).resolve(
        source_name="kegoc",
        source_url="https://example.org/page",
    )
    after = manifest.read_bytes()
    assert value["sha256"] == "f" * 64
    assert before == after


def test_normalize_document_url_removes_fragment():
    assert normalize_document_url(
        "https://EXAMPLE.org/a#x"
    ) == "https://example.org/a"



def test_v13_9b1_manifest_path_and_trailing_slash(
    tmp_path,
):
    root = tmp_path / "web"
    source_dir = (
        root
        / "gem-hydropower"
    )

    source_dir.mkdir(
        parents=True
    )

    sha = (
        "3a8856494f72cc830c1e98ce88cff410"
        "e3a46f7c84577615c81b51bc29841425"
    )

    snapshot_path = (
        "storage\\bronze\\web\\"
        "gem-hydropower\\"
        f"{sha}.html"
    )

    manifest = (
        source_dir
        / "snapshots.jsonl"
    )

    manifest.write_text(
        json.dumps(
            {
                "source_name":
                    "gem-hydropower",

                "source_url":
                    "https://globalenergymonitor.org/"
                    "projects/"
                    "global-hydropower-tracker",

                "sha256":
                    sha,

                "path":
                    snapshot_path,

                "retrieved_at":
                    "2026-08-21T13:13:53.135189+00:00",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    resolver = SnapshotManifestResolver(
        roots=[root]
    )

    value = resolver.resolve(
        source_name=(
            "gem-hydropower"
        ),
        source_url=(
            "https://globalenergymonitor.org/"
            "projects/"
            "global-hydropower-tracker/"
        ),
    )

    assert value["sha256"] == sha

    assert (
        value["bronze_path"]
        == snapshot_path
    )

    assert (
        value["retrieved_at"]
        == "2026-08-21T13:13:53.135189+00:00"
    )


def test_v13_9b1_trailing_slash_identity():
    without_slash = (
        normalize_document_url(
            "https://example.org/"
            "some/page"
        )
    )

    with_slash = (
        normalize_document_url(
            "https://example.org/"
            "some/page/"
        )
    )

    assert (
        without_slash
        == with_slash
    )

    # Root URL must remain valid.
    assert (
        normalize_document_url(
            "https://example.org/"
        )
        == "https://example.org/"
    )
