from datetime import datetime, timedelta

from app.models.betting_plan import BettingPlan, PlanStatus
from app.models.invitation import Invitation, InvitationStatus
from app.models.user import User, Gender
from app.services.invitation_email_service import InvitationEmailService


class FakeSMTP:
    sent_messages = []

    def __init__(self, host, port, timeout):
        self.host = host
        self.port = port
        self.timeout = timeout

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def starttls(self):
        pass

    def login(self, username, password):
        assert username == "smtp-user"
        assert password == "smtp-password"

    def send_message(self, message):
        self.sent_messages.append(message)


def test_unconfigured_invitation_email_is_explicitly_pending(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "INVITATION_SMTP_HOST", "")
    status, error = InvitationEmailService.deliver(
        Invitation(invitee_email="new@example.com", invite_token="token"),
        BettingPlan(start_date=datetime.utcnow(), end_date=datetime.utcnow() + timedelta(days=7)),
        User(nickname="邀请人"),
    )
    assert status == "pending_delivery"
    assert error is None


def test_configured_invitation_email_reports_success(monkeypatch):
    from app.config import settings
    import app.services.invitation_email_service as module

    monkeypatch.setattr(settings, "INVITATION_SMTP_HOST", "smtp.example.com")
    monkeypatch.setattr(settings, "INVITATION_SMTP_FROM", "no-reply@example.com")
    monkeypatch.setattr(settings, "INVITATION_SMTP_USERNAME", "smtp-user")
    monkeypatch.setattr(settings, "INVITATION_SMTP_PASSWORD", "smtp-password")
    monkeypatch.setattr(module.smtplib, "SMTP", FakeSMTP)
    FakeSMTP.sent_messages = []

    status, error = InvitationEmailService.deliver(
        Invitation(invitee_email="new@example.com", invite_token="token"),
        BettingPlan(start_date=datetime.utcnow(), end_date=datetime.utcnow() + timedelta(days=7)),
        User(nickname="邀请人"),
    )
    assert status == "sent"
    assert error is None
    assert FakeSMTP.sent_messages[0]["To"] == "new@example.com"
    assert "api/invite/token" in FakeSMTP.sent_messages[0].get_content()
