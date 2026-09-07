from backend.agent_hub.schemas import (
    DecisionRequest,
    DigestRequest,
    ThreadCreate,
    ThreadUpdate,
)


def test_decision_request_accepts_thread():
    payload = DecisionRequest(
        question="Как росла выработка ГЭС?",
        thread_id=7,
    )
    assert payload.thread_id == 7


def test_digest_request_accepts_thread():
    payload = DigestRequest(
        thread_id=9,
    )
    assert payload.thread_id == 9


def test_thread_create_default_title():
    payload = ThreadCreate()
    assert payload.title == "Новый чат"


def test_thread_update_title():
    payload = ThreadUpdate(
        title="Гидроэнергетика",
    )
    assert payload.title == "Гидроэнергетика"
