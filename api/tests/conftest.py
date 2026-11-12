from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base, get_session
from app.main import app


@pytest.fixture(autouse=True)
def session_factory() -> Iterator[sessionmaker[Session]]:
    """Give every test its own empty in-memory database, so pantry.db is never touched."""
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)

    def override_get_session() -> Iterator[Session]:
        with factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_get_session
    yield factory
    app.dependency_overrides.pop(get_session, None)
    engine.dispose()


@pytest.fixture(autouse=True)
def no_real_llm(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail loudly if a test reaches a real LLM. Tests that need one patch in a fake."""

    def refuse():
        raise RuntimeError("Tests must not call a real LLM. Patch app.agents.graph.get_llm.")

    monkeypatch.setattr("app.agents.graph.get_llm", refuse)


@pytest.fixture(autouse=True)
def no_real_recipes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep TheMealDB off the network in tests. Tests that need recipes patch in their own."""
    monkeypatch.setattr("app.agents.graph.find_recipes", lambda *args, **kwargs: [])
