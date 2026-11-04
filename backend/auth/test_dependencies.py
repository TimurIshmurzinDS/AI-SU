from types import SimpleNamespace

from backend.auth import dependencies


class _SessionSpy:
    def __init__(self, user):
        self.user = user
        self.events: list[tuple[str, object | None]] = []

    def get(self, _model, user_id):
        self.events.append(("get", user_id))
        return self.user

    def expunge(self, user):
        self.events.append(("expunge", user))

    def rollback(self):
        self.events.append(("rollback", None))


def test_current_user_releases_read_transaction_before_route_work(monkeypatch):
    user = SimpleNamespace(id=7, is_active=True)
    db = _SessionSpy(user)
    request = SimpleNamespace(cookies={})
    monkeypatch.setattr(dependencies, "decode_access_token", lambda _token: {"sub": "7"})

    resolved = dependencies.get_current_user(request, bearer_token="valid", db=db)

    assert resolved is user
    assert db.events == [
        ("get", 7),
        ("expunge", user),
        ("rollback", None),
    ]
