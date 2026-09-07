from datetime import time

from backend.agent_hub.scheduler import build_trigger, validate_schedule


def base():
    return {
        "enabled": True,
        "frequency": "weekly",
        "interval_value": 1,
        "weekday": 0,
        "run_time": time(3, 0),
        "timezone": "Asia/Almaty",
        "parser_mode": "changed_only",
    }


def test_default_weekly_schedule_is_valid():
    cfg = base()
    validate_schedule(cfg)
    trigger = build_trigger(cfg)
    assert trigger is not None


def test_custom_every_n_days_is_valid():
    cfg = base()
    cfg["frequency"] = "every_n_days"
    cfg["interval_value"] = 3
    validate_schedule(cfg)
    assert build_trigger(cfg) is not None


def test_invalid_weekday_rejected():
    cfg = base()
    cfg["weekday"] = 9
    try:
        validate_schedule(cfg)
    except ValueError:
        return
    raise AssertionError("invalid weekday was accepted")
