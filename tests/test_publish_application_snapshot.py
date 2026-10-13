from scripts import publish_application_snapshot as publisher


def test_publish_current_preserves_uuid_ingestion_job_id(monkeypatch):
    job_id = "70f5a8c4-be32-4dde-8e47-c9a411831f95"
    monkeypatch.setattr(
        publisher,
        "read_snapshot",
        lambda: {"latest_ingestion_job_id": job_id, "stores": {"dwh": {}}},
    )
    monkeypatch.setattr(publisher, "collect_counts", lambda: {"dwh": {"status": "ok"}})
    captured = {}

    def publish_snapshot(effective_job_id, before, after):
        captured.update(job_id=effective_job_id, before=before, after=after)
        return {"latest_ingestion_job_id": effective_job_id}

    monkeypatch.setattr(publisher, "publish_snapshot", publish_snapshot)

    result = publisher.publish_current()

    assert result["latest_ingestion_job_id"] == job_id
    assert captured["job_id"] == job_id


def test_publish_current_is_idempotent_when_stores_are_unchanged(monkeypatch):
    previous = {
        "snapshot_id": "snapshot-fixed",
        "latest_ingestion_job_id": "job-fixed",
        "stores": {"dwh": {"status": "ok"}},
    }
    monkeypatch.setattr(publisher, "read_snapshot", lambda: previous)
    monkeypatch.setattr(publisher, "collect_counts", lambda: previous["stores"])
    monkeypatch.setattr(
        publisher,
        "publish_snapshot",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("unchanged stores must not create a new snapshot")
        ),
    )

    assert publisher.publish_current() is previous
