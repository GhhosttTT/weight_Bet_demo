"""Verify the public entry point and irreversible actions using synthetic identities."""
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.database import Base, get_db
from app.main import app
from app.models import AuthHandoff, Balance, User
from app.redis_client import FakeRedis
from app.services.auth_service import AuthService

ORIGIN = "https://deletion.test"
EMAIL = "member@example.org"
GOOGLE = {"id_token": "mock-id", "nonce": "test-deletion-nonce", "existing_only": True}


@pytest.fixture()
def web(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False)

    def use_database():
        with session() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, use_database)
    monkeypatch.setattr(settings, "PUBLIC_API_URL", ORIGIN)
    monkeypatch.setattr(settings, "ALLOWED_ORIGINS", "https://app.test")
    monkeypatch.setattr(settings, "ALLOWED_HOSTS", "deletion.test")
    monkeypatch.setattr(settings, "GOOGLE_WEB_CLIENT_ID", "")
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_IDS", "12345-web.apps.googleusercontent.com")
    cache = FakeRedis()
    monkeypatch.setattr("app.middleware.rate_limit.get_redis", lambda: cache)
    claims = dict(iss="https://accounts.google.com", sub="test-google-user", email_verified=True,
                  email=EMAIL, nonce=GOOGLE["nonce"], name="Test Member")
    try:
        with patch("app.services.auth_service.id_token.verify_oauth2_token", return_value=claims):
            with TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}) as client:
                yield client, session
    finally:
        engine.dispose()


def test_public_page_uses_per_request_nonce_and_no_credential_storage(web, monkeypatch):
    client, _ = web
    response = client.get("/delete-account")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert "Weight Bet" in response.text and 'id="erase" disabled' in response.text
    assert "localStorage" not in response.text and "sessionStorage" not in response.text
    policy = response.headers["content-security-policy"]
    assert "unsafe-inline" not in policy and "accounts.google.com" not in policy
    assert client.get("/delete-account").headers["content-security-policy"] != policy
    monkeypatch.setattr(settings, "GOOGLE_WEB_CLIENT_ID", settings.GOOGLE_CLIENT_IDS)
    response = client.get("/delete-account")
    assert settings.GOOGLE_CLIENT_IDS in response.text
    assert "https://accounts.google.com/gsi/" in response.headers["content-security-policy"]
    assert response.headers["cross-origin-opener-policy"] == "same-origin-allow-popups"


def test_google_management_cannot_create_or_silently_link_user(web):
    client, session = web
    assert client.post("/api/auth/google", json=GOOGLE).status_code == 401
    with session() as db:
        assert db.query(User).count() == 0
    member = dict(email=EMAIL, password="fixture-only", nickname="Member",
                  height=155, age=32, current_weight=61, gender="female")
    assert client.post("/api/auth/register", json=member).is_success
    assert client.post("/api/auth/google", json=GOOGLE).status_code == 401
    with session() as db:
        assert db.query(User).one().google_subject is None


def test_delete_revokes_google_session_and_open_handoff(web):
    client, session = web
    created = client.post("/api/auth/google", json=dict(GOOGLE, existing_only=False)).json()
    login = client.post("/api/auth/google", json=GOOGLE).json()
    uid = created["user_id"]
    assert login["user_id"] == uid
    with session() as db:
        code = AuthService.create_handoff(db, db.get(User, uid))
    path = "/api/users/" + uid
    auth = {"Authorization": "Bearer " + login["access_token"]}
    assert client.delete(path).status_code in (401, 403)
    assert client.delete(path, headers={**auth, "Origin":"https://unrelated.test"}).status_code == 403
    assert client.delete(path, headers=auth).status_code == 200
    with session() as db:
        assert db.get(User, uid).google_subject is None
        assert db.query(AuthHandoff).count() == 0
    assert client.get(path, headers=auth).status_code == 401
    assert client.post("/api/auth/refresh", json={"refresh_token":created["refresh_token"]}).status_code == 401
    assert client.post("/api/auth/handoff/redeem", json={"code":code}).status_code == 400
    assert client.post("/api/auth/google", json=GOOGLE).status_code == 401


def test_stripe_balance_must_survive_deletion_attempt(web, monkeypatch):
    client, session = web
    monkeypatch.setattr(settings, "PAYMENT_PROVIDER", "stripe")
    login = client.post("/api/auth/google", json=dict(GOOGLE, existing_only=False)).json()
    uid = login["user_id"]
    with session() as db:
        db.get(Balance, uid).available_balance = 12.50
        db.commit()
    auth = {"Authorization":"Bearer " + login["access_token"]}
    assert client.delete("/api/users/" + uid, headers=auth).status_code == 409
    with session() as db:
        assert db.get(Balance, uid).available_balance == 12.50
        assert db.get(User, uid).email == EMAIL
