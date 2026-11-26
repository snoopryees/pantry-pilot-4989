from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import get_current_user_id
from app.db import Base, get_session, get_session_factory
from app.main import app
from app.services import openfoodfacts

TEST_USER = "test-user"


@pytest.fixture(autouse=True)
def session_factory() -> Iterator[sessionmaker[Session]]:
    """Give every test its own empty in-memory database, so the real one is never touched."""
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)

    def override_get_session() -> Iterator[Session]:
        with factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_get_session
    # Background work (receipt scans) opens its own sessions: same test database.
    app.dependency_overrides[get_session_factory] = lambda: factory
    yield factory
    app.dependency_overrides.pop(get_session, None)
    app.dependency_overrides.pop(get_session_factory, None)
    engine.dispose()


@pytest.fixture(autouse=True)
def signed_in() -> Iterator[None]:
    """Every request is from TEST_USER, unless a test calls `sign_in_as` or `sign_out`."""
    sign_in_as(TEST_USER)
    yield
    app.dependency_overrides.pop(get_current_user_id, None)


def sign_in_as(user_id: str) -> None:
    app.dependency_overrides[get_current_user_id] = lambda: user_id


def sign_out() -> None:
    """Use the real token check, so requests need a genuine Supabase token."""
    app.dependency_overrides.pop(get_current_user_id, None)


@pytest.fixture(autouse=True)
def no_real_llm(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail loudly if a test reaches a real LLM. Tests that need one patch in a fake."""

    def refuse(*_args, **_kwargs):
        raise RuntimeError("Tests must not call a real LLM. Patch app.agents.graph.get_llm.")

    monkeypatch.setattr("app.agents.graph.get_llm", refuse)
    monkeypatch.setattr("app.services.name_decode.get_llm", refuse)
    monkeypatch.setattr("app.services.haul_vision._vision_model", refuse)


@pytest.fixture(autouse=True)
def no_receipt_reader(monkeypatch: pytest.MonkeyPatch) -> None:
    """Never load the real receipt model in tests, even where it's installed: /receipts gives the
    sample receipt. Pipeline tests call build_receipt with made-up lines instead."""
    monkeypatch.setattr("app.services.receipt_reader.available", lambda: False)


@pytest.fixture(autouse=True)
def fresh_off_cache() -> Iterator[None]:
    """Each test starts with an empty Open Food Facts cache, so answers don't leak between tests."""
    openfoodfacts.clear_cache()
    yield
    openfoodfacts.clear_cache()


@pytest.fixture(autouse=True)
def no_real_recipes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep TheMealDB off the network in tests. Tests that need recipes patch in their own."""
    monkeypatch.setattr("app.agents.graph.find_recipes", lambda *args, **kwargs: [])
