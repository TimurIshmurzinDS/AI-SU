import os
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[2]

load_dotenv(PROJECT_ROOT / ".env")


class Settings:
    project_root = PROJECT_ROOT

    data_dir = PROJECT_ROOT / "backend" / "data"
    source_dir = data_dir / "source"
    incoming_dir = data_dir / "incoming"
    processed_dir = data_dir / "processed"

    anthropic_api_key = os.getenv(
        "ANTHROPIC_API_KEY",
        "",
    )

    claude_model = os.getenv(
        "CLAUDE_MODEL",
        "claude-haiku-4-5-20251001",
    )

    graphdb_url = os.getenv(
        "GRAPHDB_URL",
        "http://localhost:7200",
    )

    graphdb_repository = os.getenv(
        "GRAPHDB_REPOSITORY",
        "energy-water",
    )

    graphdb_user = os.getenv(
        "GRAPHDB_USER",
        "",
    )

    graphdb_password = os.getenv(
        "GRAPHDB_PASSWORD",
        "",
    )


settings = Settings()