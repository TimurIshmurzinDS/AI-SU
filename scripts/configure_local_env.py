"""Complete the ignored local .env and rotate live local PostgreSQL passwords.

Secret values are never printed. The script preserves unknown variables, including
publishing credentials, and only manages the application runtime keys below.
"""

from __future__ import annotations

import argparse
import secrets
import subprocess
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit, urlunsplit


ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = ROOT / ".env"

DEFAULTS = {
    "APP_ENV": "development",
    "REGISTRATION_ENABLED": "true",
    "ALLOWED_HOSTS": "localhost,127.0.0.1",
    "CORS_ORIGINS": "http://localhost:5173,http://127.0.0.1:5173",
    "FRONTEND_URL": "http://localhost:5173",
    "PASSWORD_RESET_EXPIRE_MINUTES": "30",
    "PASSWORD_RESET_DEV_MODE": "false",
    "SMTP_HOST": "",
    "SMTP_PORT": "587",
    "SMTP_USERNAME": "",
    "SMTP_PASSWORD": "",
    "SMTP_FROM": "",
    "SMTP_STARTTLS": "true",
    "SMTP_USE_SSL": "false",
    "CLAUDE_MODEL": "claude-sonnet-4-6",
    "JWT_ALGORITHM": "HS256",
    "ACCESS_TOKEN_EXPIRE_MINUTES": "60",
    "GRAPHDB_URL": "http://localhost:7201",
    "GRAPHDB_REPOSITORY": "hydro-kg",
    "GRAPHDB_USER": "",
    "GRAPHDB_PASSWORD": "",
    "GRAPHDB_SEMANTIC_GRAPH": "https://aiforenergy.kz/graph/semantic",
    "GRAPHDB_PROVENANCE_GRAPH": "https://aiforenergy.kz/graph/provenance",
    "EO_PROVIDER_ENABLED": "false",
    "EO_PROVIDER": "copernicus_stac",
    "CDSE_STAC_URL": "https://stac.dataspace.copernicus.eu/v1",
    "CDSE_S3_ENDPOINT": "eodata.dataspace.copernicus.eu",
    "QGIS_WMS_INTERNAL_URL": "http://localhost:8081/qgis-server/",
    "QGIS_WMS_VERSION": "1.3.0",
    "PARSER_AUTOMATION_TIMEOUT_SECONDS": "3600",
    "PLATFORM_ADMIN_EMAILS": "",
}


def parse_env(text: str) -> tuple[list[str], dict[str, str]]:
    lines = text.splitlines()
    values: dict[str, str] = {}
    for raw in lines:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or "=" not in raw:
            continue
        name, value = raw.split("=", 1)
        values[name.strip()] = value.strip()
    return lines, values


def set_value(lines: list[str], name: str, value: str) -> None:
    prefix = f"{name}="
    for index, raw in enumerate(lines):
        if raw.startswith(prefix):
            lines[index] = prefix + value
            return
    if lines and lines[-1].strip():
        lines.append("")
    lines.append(prefix + value)


def random_secret(length: int = 48) -> str:
    return secrets.token_urlsafe(length)


def database_password(url: str) -> str | None:
    parsed = urlsplit(url)
    return unquote(parsed.password) if parsed.password else None


def database_url(template: str, password: str) -> str:
    parsed = urlsplit(template)
    username = parsed.username or ""
    host = parsed.hostname or "localhost"
    port = f":{parsed.port}" if parsed.port else ""
    userinfo = f"{quote(username, safe='')}:{quote(password, safe='')}@"
    return urlunsplit((parsed.scheme, f"{userinfo}{host}{port}", parsed.path, parsed.query, parsed.fragment))


def rotate_role(container: str, user: str, database: str, password: str) -> None:
    escaped = password.replace("'", "''")
    sql = f"ALTER ROLE {user} WITH PASSWORD '{escaped}';\n"
    completed = subprocess.run(
        ["docker", "exec", "-i", container, "psql", "-v", "ON_ERROR_STOP=1", "-U", user, "-d", database],
        input=sql,
        text=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(f"Password rotation failed for {container} (exit {completed.returncode}).")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rotate-live-databases", action="store_true")
    parser.add_argument("--app-db-password")
    parser.add_argument("--dwh-db-password")
    args = parser.parse_args()
    if not ENV_PATH.is_file():
        raise SystemExit(".env is missing; copy .env.example first.")

    lines, values = parse_env(ENV_PATH.read_text(encoding="utf-8-sig"))
    for name, value in DEFAULTS.items():
        if name not in values:
            set_value(lines, name, value)
            values[name] = value

    for name, size in (
        ("JWT_SECRET_KEY", 48),
        ("CREDENTIAL_ENCRYPTION_KEY", 32),
        ("APP_DB_PASSWORD", 32),
        ("DWH_DB_PASSWORD", 32),
    ):
        if not values.get(name):
            values[name] = random_secret(size)
            set_value(lines, name, values[name])

    if args.app_db_password:
        values["APP_DB_PASSWORD"] = args.app_db_password
        set_value(lines, "APP_DB_PASSWORD", values["APP_DB_PASSWORD"])
    if args.dwh_db_password:
        values["DWH_DB_PASSWORD"] = args.dwh_db_password
        set_value(lines, "DWH_DB_PASSWORD", values["DWH_DB_PASSWORD"])

    app_template = values.get("DATABASE_URL") or "postgresql+psycopg://ai_energy@127.0.0.1:5434/ai_energy"
    dwh_template = values.get("DWH_DATABASE_URL") or "postgresql+psycopg://hydro@127.0.0.1:5433/hydro_dwh"
    old_app_password = database_password(app_template)
    old_dwh_password = database_password(dwh_template)

    if args.rotate_live_databases:
        rotated: list[tuple[str, str, str, str | None]] = []
        try:
            rotate_role("ai-energy-postgres", "ai_energy", "ai_energy", values["APP_DB_PASSWORD"])
            rotated.append(("ai-energy-postgres", "ai_energy", "ai_energy", old_app_password))
            rotate_role("hydro-data-platform-dwh", "hydro", "hydro_dwh", values["DWH_DB_PASSWORD"])
            rotated.append(("hydro-data-platform-dwh", "hydro", "hydro_dwh", old_dwh_password))
        except Exception:
            for container, user, database, old_password in reversed(rotated):
                if old_password:
                    rotate_role(container, user, database, old_password)
            raise

    set_value(lines, "DATABASE_URL", database_url(app_template, values["APP_DB_PASSWORD"]))
    set_value(lines, "DWH_DATABASE_URL", database_url(dwh_template, values["DWH_DB_PASSWORD"]))
    ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("Local .env completed; managed secret values were not displayed.")
    print("Managed runtime keys: " + ", ".join(sorted({*DEFAULTS, "JWT_SECRET_KEY", "CREDENTIAL_ENCRYPTION_KEY", "APP_DB_PASSWORD", "DWH_DB_PASSWORD", "DATABASE_URL", "DWH_DATABASE_URL"})))


if __name__ == "__main__":
    main()
