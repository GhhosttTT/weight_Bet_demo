"""服务端 Refresh Token 轮换与吊销测试。"""

import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models.user import Gender, User
from app.models.device_token import DeviceToken, Platform
from app.schemas.auth import LoginRequest
from app.services.auth_service import AuthService
from app.middleware.auth import get_current_user
from app.utils.security import hash_password


@pytest.fixture()
def auth_db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine)()
    db.add(User(
        id="refresh-user-001", email="refresh@example.com", password_hash=hash_password("secret123"),
        nickname="Refresh User", gender=Gender.OTHER, age=30, height=170,
        current_weight=70, target_weight=65,
    ))
    db.commit()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_refresh_token_is_rotated_and_old_token_cannot_be_replayed(auth_db):
    first = AuthService.login(auth_db, LoginRequest(email="refresh@example.com", password="secret123"))
    second = AuthService.refresh_token(auth_db, first.refresh_token)

    assert second.refresh_token != first.refresh_token
    with pytest.raises(HTTPException) as error:
        AuthService.refresh_token(auth_db, first.refresh_token)
    assert error.value.status_code == 401


def test_logout_revokes_refresh_token(auth_db):
    result = AuthService.login(auth_db, LoginRequest(email="refresh@example.com", password="secret123"))
    auth_db.add(DeviceToken(id="device-refresh-001", user_id="refresh-user-001", token="device-token", platform=Platform.ANDROID))
    auth_db.commit()
    AuthService.revoke_refresh_token(auth_db, result.refresh_token)

    with pytest.raises(HTTPException) as error:
        AuthService.refresh_token(auth_db, result.refresh_token)
    assert error.value.status_code == 401
    assert auth_db.query(DeviceToken).count() == 0


def test_logout_immediately_revokes_access_token_for_the_same_session(auth_db):
    result = AuthService.login(auth_db, LoginRequest(email="refresh@example.com", password="secret123"))
    credentials = HTTPAuthorizationCredentials(
        scheme="Bearer",
        credentials=result.access_token,
    )

    assert get_current_user(credentials, auth_db).id == "refresh-user-001"
    AuthService.revoke_refresh_token(auth_db, result.refresh_token)

    with pytest.raises(HTTPException) as error:
        get_current_user(credentials, auth_db)
    assert error.value.status_code == 401


def test_legacy_access_token_can_be_disabled_after_migration(auth_db, monkeypatch):
    from app.utils.security import create_access_token

    token = create_access_token({"sub": "refresh-user-001"})
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    monkeypatch.setattr("app.middleware.auth.settings.ALLOW_LEGACY_ACCESS_TOKENS", False)

    with pytest.raises(HTTPException) as error:
        get_current_user(credentials, auth_db)

    assert error.value.status_code == 401
    assert "版本已过期" in error.value.detail


def test_auth_handoff_is_single_use_and_returns_a_new_session(auth_db):
    user = auth_db.query(User).filter(User.id == "refresh-user-001").one()
    code = AuthService.create_handoff(auth_db, user)
    result = AuthService.redeem_handoff(auth_db, code)

    assert result.user_id == user.id
    assert result.access_token
    assert result.refresh_token
    with pytest.raises(HTTPException) as error:
        AuthService.redeem_handoff(auth_db, code)
    assert error.value.status_code == 400


def test_expired_auth_handoff_cannot_be_redeemed(auth_db):
    from app.models.auth_handoff import AuthHandoff
    import hashlib
    from datetime import datetime, timedelta

    code = "expired-handoff-code-12345678901234567890"
    auth_db.add(AuthHandoff(
        id="expired-handoff-001", user_id="refresh-user-001",
        code_hash=hashlib.sha256(code.encode("utf-8")).hexdigest(),
        expires_at=datetime.utcnow() - timedelta(minutes=1),
    ))
    auth_db.commit()
    with pytest.raises(HTTPException) as error:
        AuthService.redeem_handoff(auth_db, code)
    assert error.value.status_code == 400
