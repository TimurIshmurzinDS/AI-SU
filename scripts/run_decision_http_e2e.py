"""Run browser-path Decision Agent checks against a live backend."""
from __future__ import annotations

import argparse
import json
import time
import uuid
from pathlib import Path

import httpx


QUESTIONS = [
    "Какие реки есть в Иле-Балхашском бассейне?",
    "Какие ГЭС есть? Какая самая мощная? Есть ли квартальная разница?",
    "Сделай анализ датасета.",
    "Сделай анализ водных ресурсов за 2025 год.",
    "Какие единицы измерения используются в данных о выработке ГЭС и расходе воды?",
    "Какие ГЭС Иле-Балхашского бассейна связаны с подтверждёнными реками?",
    "Найди гидропосты на реке Или и выбери пост с наибольшим числом наблюдений за 2024–2026 годы.",
    "Каков импакт ГЭС на расход воды?",
    "Есть ли связь между выработкой ГЭС и расходом воды? Покажи число периодов и корреляцию.",
    "Что известно о качестве воды?",
    "Какие водохранилища и озёра представлены в бассейне?",
    "Покажи основные пробелы покрытия ГЭС и гидропостов.",
    "Отсортируй ГЭС по подтверждённой мощности.",
    "Какие источники данных использует платформа?",
    "Покажи пространственное покрытие ГЭС, гидропостов, рек и озёр.",
    "Какие тарифные данные есть по гидроэнергетике?",
    "Какие данные о рабочих местах на ГЭС доступны?",
    "Дай общий обзор рек, гидропостов и гидрологических наблюдений.",
    "Бақылау саны ең көп гидропостты тап.",
    "Деректер жиынтығына және оның негізгі қабаттарына шолу жаса.",
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    email = f"decision-e2e-{int(time.time())}-{uuid.uuid4().hex[:6]}@example.com"
    password = f"E2e-{uuid.uuid4().hex}!"
    rows = []
    with httpx.Client(base_url=args.base_url, timeout=240) as client:
        register = client.post("/api/auth/register", json={
            "email": email, "password": password, "full_name": "Decision E2E",
        })
        register.raise_for_status()
        login = client.post("/api/auth/login", json={"email": email, "password": password})
        login.raise_for_status()
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        for index, question in enumerate(QUESTIONS, 1):
            response = client.post("/api/agent-hub/decision", headers=headers, json={
                "question": question, "model_provider": "ai_su_local",
            })
            payload = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
            content = str(payload.get("content_markdown") or "")
            forbidden = (
                "no source-backed evidence was retrieved",
                "доступных данных недостаточно для более сильного вывода",
            )
            passed = (
                response.status_code == 200 and payload.get("status") == "completed"
                and content.startswith("# Ответ") and len(content) >= 120
                and not any(value in content.casefold() for value in forbidden)
            )
            row = {
                "index": index, "question": question, "http_status": response.status_code,
                "report_status": payload.get("status"), "report_id": payload.get("id"),
                "provider": payload.get("provider"), "content_length": len(content),
                "pass": passed, "preview": content[:500],
            }
            rows.append(row)
            print(f"[{index:02d}/{len(QUESTIONS)}] {'PASS' if passed else 'FAIL'} {question}", flush=True)
    passed = sum(row["pass"] for row in rows)
    result = {
        "base_url": args.base_url, "sample_size": len(rows), "passed": passed,
        "pass_rate": round(passed / len(rows), 4), "rows": rows,
    }
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "rows"}, ensure_ascii=False, indent=2))
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
