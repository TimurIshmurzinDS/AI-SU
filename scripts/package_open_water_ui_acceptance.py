"""Build an exclusive, whitelist-only hand-off; never package credentials/data."""
from pathlib import Path
import hashlib
import json
import zipfile


ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "release/AI-SU_UI_ACCEPTANCE_2026_10_27.zip"
FILES = (
    "scripts/verify_open_water_ui.mjs",
    "scripts/open_water_ui_contract.mjs",
    "frontend/src/features/surfaceArea/serverAcceptance.test.mjs",
    "docs/OPEN_WATER_UI_ACCEPTANCE_RU.md",
)


def main():
    payload = {name: (ROOT / name).read_bytes() for name in FILES}
    manifest = {
        "kind": "READ_ONLY_BROWSER_ACCEPTANCE_TOOL_NOT_DATA_OR_DEPLOYMENT_PATCH",
        "version": "2026-10-27",
        "public_server_acceptance": "NOT_RUN_BY_THIS_PACKAGE",
        "scientific_validation": "COMPUTED_UNVALIDATED",
        "required": ["Linux", "Node.js 20+", "installed @playwright/test and Chromium/Chrome",
                     "new saved uniquely titled full-window report", "private QA credential file"],
        "mutations": "Explicit login only; browser writes blocked; no report/container/archive changes",
        "files": [{"path": name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                  for name, data in payload.items()],
        "test_scope": "Synthetic contracts; not a real-server or scientific acceptance receipt",
        "self_test_notes": [
            "Run tests from an extracted tree with a .tmp directory; create it first if absent.",
            "Node.js 22.6+ is required for the documented --experimental-strip-types test command.",
            "Current CLI smoke tests require an extraction path without spaces or URL-escaped characters.",
        ],
    }
    payload["manifest.json"] = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode()
    payload["READ_ME_FIRST_RU.txt"] = (
        "AI-SU: проверка сохранённого отчёта, не обновление приложения и не архив данных.\n"
        "Распакуйте в ОТДЕЛЬНУЮ папку. Не перезаписывайте серверный код.\n"
        "Читайте docs/OPEN_WATER_UI_ACCEPTANCE_RU.md.\n"
        "При запуске из отдельной папки укажите --frontend-dir /путь/к/проекту/frontend.\n"
        "Нужны уже установленные Playwright и Chrome/Chromium; пакет ничего не скачивает.\n"
        "Владелец сначала создаёт и сохраняет свежий отчёт за 21.10.2023–21.10.2026.\n"
        "Затем запускает команду из инструкции с фактическим ID и приватным файлом учётной записи.\n"
        "Пароли в этот ZIP не входят и не должны в него добавляться.\n"
        "PASS при реальном запуске подтверждает только указанные технические UI-проверки.\n"
        "Создание отчёта и научная точность классификации этим инструментом не подтверждаются.\n"
        "Самотест: Node.js 22.6+, папка .tmp в корне распаковки, путь без пробелов.\n"
        "node --experimental-strip-types --test frontend/src/features/surfaceArea/serverAcceptance.test.mjs\n"
    ).encode()
    TARGET.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(TARGET, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, data in payload.items():
            archive.writestr(name, data)
    with zipfile.ZipFile(TARGET) as archive:
        assert archive.testzip() is None
        assert set(archive.namelist()) == set(payload)
        for name, data in payload.items():
            assert archive.read(name) == data, name
    digest = hashlib.sha256(TARGET.read_bytes()).hexdigest()
    with TARGET.with_suffix(".zip.sha256").open("x", encoding="ascii") as sidecar:
        sidecar.write(f"{digest}  {TARGET.name}\n")
    print(json.dumps({"path": str(TARGET), "bytes": TARGET.stat().st_size,
                      "members": len(payload), "sha256": digest}))


if __name__ == "__main__":
    main()
