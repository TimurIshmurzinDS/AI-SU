import os

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker


load_dotenv()


DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://ai_energy:ai_energy_dev_password@localhost:5432/ai_energy",
)


engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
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
