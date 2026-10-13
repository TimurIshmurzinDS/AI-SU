import os

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker


load_dotenv()


DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://ai_energy:ai_energy_dev_password@127.0.0.1:5432/ai_energy",
)

# Docker publishes the application database on IPv4 loopback only.  On some
# Windows hosts ``localhost`` resolves to ::1 first and psycopg waits for the
# IPv6 attempt to time out before trying 127.0.0.1, stalling application import.
if "@localhost:" in DATABASE_URL:
    DATABASE_URL = DATABASE_URL.replace("@localhost:", "@127.0.0.1:")


engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    connect_args={"connect_timeout": 5},
)


SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
)


class Base(DeclarativeBase):
    pass


def apply_safe_migrations() -> None:
    """Apply additive, data-preserving schema updates for the local MVP."""

    if engine.dialect.name != "postgresql":
        return
    with engine.begin() as connection:
        connection.execute(
            text(
                "ALTER TABLE users "
                "ADD COLUMN IF NOT EXISTS updated_at "
                "TIMESTAMPTZ NOT NULL DEFAULT NOW()"
            )
        )
        connection.execute(
            text(
                "ALTER TABLE user_settings "
                "ADD COLUMN IF NOT EXISTS analytics_visuals JSONB NULL"
            )
        )


def get_db():
    db = SessionLocal()

    try:
        yield db
    finally:
        db.close()
