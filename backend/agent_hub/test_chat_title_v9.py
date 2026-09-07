from backend.agent_hub.routes import (
    _fallback_thread_title,
    _thread_title_from_report,
)


def test_fallback_thread_title_is_short():
    title = _fallback_thread_title(
        "Проанализируй зависимость тарифа от выработки энергии "
        "и влияние сотрудников на производство"
    )
    assert title
    assert len(title) <= 78


def test_planner_chat_title_wins():
    report = {
        "content_json": {
            "demand": {
                "chat_title": "Тариф и выработка ГЭС",
            }
        }
    }
    assert (
        _thread_title_from_report(
            report,
            "Очень длинный вопрос",
        )
        == "Тариф и выработка ГЭС"
    )


def test_thread_title_strips_quotes():
    report = {
        "content_json": {
            "demand": {
                "chat_title": '"Экология и гидроэнергия"',
            }
        }
    }
    assert (
        _thread_title_from_report(
            report,
            "question",
        )
        == "Экология и гидроэнергия"
    )
