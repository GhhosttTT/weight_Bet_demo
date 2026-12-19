"""Exercise the same flush policy as SessionLocal, with SQL foreign keys enforced."""
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from app.config import settings
from app.database import Base
from app.models import Balance, GrowthEvent, User
from app.schemas.auth import RegisterRequest
from app.services.auth_service import AuthService


@pytest.fixture
def database():
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "connect")
    def enforce_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    try:
        with Session(engine, autoflush=False) as db:
            yield db
    finally:
        engine.dispose()


def register(db, channel, monkeypatch):
    if channel == "email":
        return AuthService.register(db, RegisterRequest(
            email="integration@example.org", nickname="Local User", password="fixture-only",
            gender="female", age=30, height=168, current_weight=70,
        ))
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_IDS", "web-client-id")
    claims = dict(iss="https://accounts.google.com", aud="web-client-id", sub="mock-google-subject",
                  email_verified=True, nonce="registration-test", email="integration@example.org",
                  name="Google User")
    with patch("app.services.auth_service.id_token.verify_oauth2_token", return_value=claims):
        return AuthService.google_login(db, "test-token", nonce=claims["nonce"])


@pytest.mark.parametrize("channel", ["email", "google"])
def test_new_user_exists_before_dependent_inserts(database, channel, monkeypatch):
    result = register(database, channel, monkeypatch)
    assert database.get(User, result.user_id) is not None
    assert database.query(Balance).one().user_id == result.user_id
    tracked = database.query(GrowthEvent).filter_by(event_name="register_completed").one()
    assert tracked.user_id == result.user_id
    assert tracked.event_metadata["channel"] == channel
