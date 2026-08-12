from collections.abc import Generator

from sqlmodel import Session, SQLModel, create_engine

from app.backend.config import get_settings

_settings = get_settings()

_connect_args = {"check_same_thread": False} if _settings.database_url.startswith("sqlite") else {}

engine = create_engine(_settings.database_url, connect_args=_connect_args)


def init_db() -> None:
    """Legt die Tabellen an, falls sie noch nicht existieren."""
    SQLModel.metadata.create_all(engine)


def get_session() -> Generator[Session, None, None]:
    with Session(engine) as session:
        yield session
