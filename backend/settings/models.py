from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    JSON,
    String,
    func,
)

from sqlalchemy.orm import (
    Mapped,
    mapped_column,
)

from backend.database.db import Base


class UserSettings(Base):
    __tablename__ = "user_settings"

    id: Mapped[int] = mapped_column(
        primary_key=True,
        index=True,
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey(
            "users.id",
            ondelete="CASCADE",
        ),
        unique=True,
        nullable=False,
        index=True,
    )

    language: Mapped[str] = mapped_column(
        String(10),
        default="ru",
        nullable=False,
    )

    theme: Mapped[str] = mapped_column(
        String(20),
        default="dark",
        nullable=False,
    )

    critical_alerts: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )

    ai_agent_events: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )

    analytics_visuals: Mapped[list[dict] | None] = mapped_column(
        JSON,
        default=None,
        nullable=True,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
