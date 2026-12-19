"""推送供应商适配器测试，不访问真实 FCM/APNs。"""

from types import SimpleNamespace
from datetime import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.config import settings
from app.models.betting_plan import BettingPlan, PlanStatus
from app.models.notification_delivery import NotificationDelivery
from app.models.user import Gender, User
from app.schemas.notification import NotificationType, SendNotificationRequest
from app.services.notification_service import NotificationService


@pytest.fixture()
def reminder_db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine)()
    db.add(User(
        id="reminder-user-001", email="reminder@example.com", password_hash="hash",
        nickname="Reminder User", gender=Gender.OTHER, age=30, height=170, current_weight=70,
    ))
    db.add(BettingPlan(
        id="reminder-plan-001", creator_id="reminder-user-001", status=PlanStatus.ACTIVE,
        bet_amount=10, start_date=datetime(2026, 12, 1), end_date=datetime(2026, 12, 31),
        creator_initial_weight=70, creator_target_weight=68, creator_target_weight_loss=2,
    ))
    db.commit()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def _request():
    return SendNotificationRequest(
        user_id="user-1",
        notification_type=NotificationType.PLAN_INVITATION,
        title="计划邀请",
        body="你收到一个邀请",
        data={"plan_id": "plan-1"},
    )


def test_fcm_delivery_uses_http_v1_without_logging_token(tmp_path, monkeypatch):
    credentials_file = tmp_path / "service-account.json"
    credentials_file.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(settings, "FIREBASE_CREDENTIALS_PATH", str(credentials_file))
    monkeypatch.setattr(settings, "FCM_PROJECT_ID", "weight-bet")

    credentials = SimpleNamespace(token="oauth-token", refresh=lambda request: None)
    monkeypatch.setattr(
        "app.services.notification_service.service_account.Credentials.from_service_account_file",
        lambda *args, **kwargs: credentials,
    )

    response = SimpleNamespace(status_code=200, text="", raise_for_status=lambda: None)
    calls = []
    monkeypatch.setattr(
        "app.services.notification_service.httpx.post",
        lambda url, **kwargs: calls.append((url, kwargs)) or response,
    )

    assert NotificationService._send_fcm("device-token", _request()) is True
    assert calls[0][0].endswith("/projects/weight-bet/messages:send")
    assert calls[0][1]["json"]["message"]["token"] == "device-token"
    assert calls[0][1]["json"]["message"]["data"]["notification_type"] == "plan_invitation"


def test_invalid_provider_token_is_classified_for_cleanup(monkeypatch):
    monkeypatch.setattr(settings, "FIREBASE_CREDENTIALS_PATH", "service-account.json")
    monkeypatch.setattr(settings, "FCM_PROJECT_ID", "weight-bet")
    monkeypatch.setattr(
        "app.services.notification_service.Path.is_file",
        lambda self: True,
    )
    credentials = SimpleNamespace(token="oauth-token", refresh=lambda request: None)
    monkeypatch.setattr(
        "app.services.notification_service.service_account.Credentials.from_service_account_file",
        lambda *args, **kwargs: credentials,
    )
    response = SimpleNamespace(
        status_code=404,
        text='{"error":{"status":"UNREGISTERED"}}',
        raise_for_status=lambda: None,
    )
    monkeypatch.setattr("app.services.notification_service.httpx.post", lambda *args, **kwargs: response)

    with pytest.raises(NotificationService.InvalidDeviceToken):
        NotificationService._send_fcm("stale-token", _request())


def test_apns_delivery_builds_alert_payload(tmp_path, monkeypatch):
    key_file = tmp_path / "AuthKey.p8"
    key_file.write_text("private-key", encoding="utf-8")
    monkeypatch.setattr(settings, "APNS_KEY_ID", "KEY123")
    monkeypatch.setattr(settings, "APNS_TEAM_ID", "TEAM123")
    monkeypatch.setattr(settings, "APNS_BUNDLE_ID", "com.weightloss.betting")
    monkeypatch.setattr(settings, "APNS_PRIVATE_KEY_PATH", str(key_file))
    monkeypatch.setattr("app.services.notification_service.jwt.encode", lambda *args, **kwargs: "provider-jwt")

    response = SimpleNamespace(status_code=200, text="", raise_for_status=lambda: None)
    calls = []
    monkeypatch.setattr(
        "app.services.notification_service.httpx.post",
        lambda url, **kwargs: calls.append((url, kwargs)) or response,
    )

    assert NotificationService._send_apns("device-token", _request()) is True
    assert calls[0][0].endswith("/3/device/device-token")
    assert calls[0][1]["json"]["aps"]["alert"]["title"] == "计划邀请"


def test_dispute_notification_targets_admin_with_related_ids(monkeypatch):
    captured = []

    def capture(db, request):
        captured.append(request)
        return SimpleNamespace(success=True)

    monkeypatch.setattr(NotificationService, "send_notification", capture)
    NotificationService.send_dispute_submitted_notification(
        object(), "admin-1", "dispute-1", "settlement-1"
    )

    assert captured[0].user_id == "admin-1"
    assert captured[0].notification_type == NotificationType.DISPUTE_SUBMITTED
    assert captured[0].data == {"dispute_id": "dispute-1", "settlement_id": "settlement-1"}


def test_dispute_status_notification_targets_user_with_status_and_notes(monkeypatch):
    captured = []

    def capture(db, request):
        captured.append(request)
        return SimpleNamespace(success=True)

    monkeypatch.setattr(NotificationService, "send_notification", capture)
    NotificationService.send_dispute_status_notification(
        object(), "user-1", "dispute-1", "settlement-1", "resolved", "已核实并完成处理", "plan-1"
    )

    assert captured[0].user_id == "user-1"
    assert captured[0].notification_type == NotificationType.DISPUTE_UPDATED
    assert captured[0].title == "结算争议已处理"
    assert captured[0].body == "已核实并完成处理"
    assert captured[0].data == {
        "dispute_id": "dispute-1",
        "settlement_id": "settlement-1",
        "status": "resolved",
        "admin_notes": "已核实并完成处理",
        "plan_id": "plan-1",
        "compensation_pending": False,
    }
    normalized = NotificationService._normalized_data(captured[0])
    assert normalized["type"] == "dispute_updated"
    assert normalized["relatedId"] == "plan-1"


def test_dispute_resolved_notification_can_distinguish_pending_compensation(monkeypatch):
    captured = []

    def capture(db, request):
        captured.append(request)
        return SimpleNamespace(success=True)

    monkeypatch.setattr(NotificationService, "send_notification", capture)
    NotificationService.send_dispute_status_notification(
        object(), "user-1", "dispute-1", "settlement-1", "resolved", None, "plan-1", True
    )

    assert captured[0].title == "结算争议审核通过，待处理补偿"
    assert captured[0].data["compensation_pending"] is True


def test_daily_reminders_are_idempotent_per_user_plan_day(reminder_db, monkeypatch):
    calls = []

    def send(db, user_id, plan_id):
        calls.append((user_id, plan_id))
        return SimpleNamespace(success=True)

    monkeypatch.setattr(NotificationService, "send_check_in_reminder", send)

    first = NotificationService.send_daily_check_in_reminders(reminder_db)
    second = NotificationService.send_daily_check_in_reminders(reminder_db)

    assert first["sent"] == 1
    assert second["sent"] == 0
    assert second["failed"] == 0
    assert calls == [("reminder-user-001", "reminder-plan-001")]
    delivery = reminder_db.query(NotificationDelivery).one()
    assert delivery.status == "sent"


def test_failed_daily_reminder_can_retry(reminder_db, monkeypatch):
    outcomes = [RuntimeError("provider unavailable"), SimpleNamespace(success=True)]
    calls = []

    def send(db, user_id, plan_id):
        calls.append((user_id, plan_id))
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(NotificationService, "send_check_in_reminder", send)

    first = NotificationService.send_daily_check_in_reminders(reminder_db)
    second = NotificationService.send_daily_check_in_reminders(reminder_db)

    assert first["sent"] == 0
    assert first["failed"] == 1
    assert second["sent"] == 1
    assert calls == [
        ("reminder-user-001", "reminder-plan-001"),
        ("reminder-user-001", "reminder-plan-001"),
    ]
    assert reminder_db.query(NotificationDelivery).one().status == "sent"
