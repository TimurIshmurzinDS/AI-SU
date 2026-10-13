from backend.auth.dependencies import require_platform_admin
from backend.auth.models import User
from backend.ingestion.jobs.schemas import IngestionJobCreate
from backend.ingestion.jobs.service import IngestionJobService
from fastapi import HTTPException


def _user(user_id: int, email: str, role: str = "user") -> User:
    return User(id=user_id, email=email, full_name=None, password_hash="unused", role=role, is_active=True)


def test_ingestion_jobs_are_visible_only_to_owner(tmp_path):
    service = IngestionJobService(storage_dir=tmp_path / "jobs")
    first = service.create(IngestionJobCreate(user_id=1, source_type="file"))
    second = service.create(IngestionJobCreate(user_id=2, source_type="event"))
    assert [item.id for item in service.list(user_id=1)] == [first.id]
    assert [item.id for item in service.list(user_id=2)] == [second.id]
    assert service.get(first.id, user_id=2) is None


def test_named_platform_admin_is_allowed(monkeypatch):
    monkeypatch.setenv("PLATFORM_ADMIN_EMAILS", "timon.ishmurzin@gmail.com")
    user = _user(1, "timon.ishmurzin@gmail.com")
    assert require_platform_admin(user) is user


def test_regular_user_cannot_manage_platform(monkeypatch):
    monkeypatch.setenv("PLATFORM_ADMIN_EMAILS", "timon.ishmurzin@gmail.com")
    try:
        require_platform_admin(_user(2, "other@example.com"))
    except HTTPException as exc:
        assert exc.status_code == 403
    else:
        raise AssertionError("non-admin user was accepted")
