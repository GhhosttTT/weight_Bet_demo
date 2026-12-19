"""Stripe PaymentIntent 与 Webhook 入账测试。"""

from unittest.mock import patch
from datetime import datetime
import hashlib
import hmac
import json
import time

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.database import Base
from app.models.balance import Balance
from app.models.transaction import Transaction, TransactionStatus, TransactionType
from app.models.settlement import Settlement
from app.models.dispute import Dispute, DisputeStatus
from app.models.platform_ledger import PlatformLedgerEntry
from app.models.betting_plan import BettingPlan, PlanStatus
from app.models.growth_event import GrowthEvent
from app.models.user import Gender, User
from app.services.stripe_payment_service import StripePaymentService
from app.services.payment_service import PaymentService
from app.api.payments import withdraw, charge, _get_owned_withdrawal
from app.schemas.payment import ChargeRequest, WithdrawRequest
from app.schemas.payment import ChargeIntentRequest


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine)()
    user = User(
        id="stripe-user-001", email="stripe@example.com", password_hash="hash",
        nickname="Stripe User", gender=Gender.OTHER, age=30, height=170, current_weight=70,
        payment_method_id="pm_card_visa",
    )
    db.add(user)
    db.add(Balance(user_id=user.id, available_balance=0, frozen_balance=0))
    db.commit()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_create_intent_requires_stripe_mode(db_session, monkeypatch):
    monkeypatch.setattr(settings, "PAYMENT_PROVIDER", "demo")
    with pytest.raises(HTTPException) as error:
        StripePaymentService.create_charge_intent(db_session, "stripe-user-001", 10, "pm_card_visa")
    assert error.value.status_code == 503


def test_transaction_status_is_isolated_to_owner(db_session):
    transaction = Transaction(
        id="charge-status-001",
        user_id="stripe-user-001",
        type=TransactionType.CHARGE,
        amount=25,
        status=TransactionStatus.PENDING,
    )
    db_session.add(transaction)
    db_session.commit()

    assert PaymentService.get_transaction(db_session, "stripe-user-001", transaction.id) is not None
    assert PaymentService.get_transaction(db_session, "another-user", transaction.id) is None


def test_withdrawal_recovery_operations_are_owner_scoped(db_session):
    transaction = Transaction(
        id="withdraw-owner-scope-001",
        user_id="stripe-user-001",
        type=TransactionType.WITHDRAW,
        amount=-10,
        status=TransactionStatus.PENDING,
    )
    db_session.add(transaction)
    db_session.commit()

    assert _get_owned_withdrawal(db_session, "stripe-user-001", transaction.id).id == transaction.id
    with pytest.raises(HTTPException) as error:
        _get_owned_withdrawal(db_session, "another-user", transaction.id)
    assert error.value.status_code == 404


def test_charge_intent_requires_client_idempotency_key():
    with pytest.raises(ValueError):
        ChargeIntentRequest(amount=10)


def test_create_intent_creates_pending_transaction(db_session, monkeypatch):
    monkeypatch.setattr(settings, "PAYMENT_PROVIDER", "stripe")
    monkeypatch.setattr(settings, "STRIPE_SECRET_KEY", "sk_test_realistic")
    fake_intent = type("Intent", (), {
        "id": "pi_123", "client_secret": "secret_123", "status": "requires_action"
    })()
    with patch("app.services.stripe_payment_service.stripe.PaymentIntent.create", return_value=fake_intent) as create:
        result = StripePaymentService.create_charge_intent(
            db_session, "stripe-user-001", 10.005, idempotency_key="request-key-100005"
        )
    assert result["status"] == "requires_action"
    transaction = db_session.query(Transaction).one()
    assert transaction.status == TransactionStatus.PENDING
    assert transaction.amount == 10.01
    assert create.call_args[1]["amount"] == 1001
    assert "payment_method" not in create.call_args[1]


def test_create_intent_reuses_client_idempotency_key(db_session, monkeypatch):
    monkeypatch.setattr(settings, "PAYMENT_PROVIDER", "stripe")
    monkeypatch.setattr(settings, "STRIPE_SECRET_KEY", "sk_test_realistic")
    fake_intent = type("Intent", (), {
        "id": "pi_idempotent", "client_secret": "secret_idempotent", "status": "requires_action"
    })()
    with patch("app.services.stripe_payment_service.stripe.PaymentIntent.create", return_value=fake_intent) as create:
        first = StripePaymentService.create_charge_intent(
            db_session, "stripe-user-001", 20, idempotency_key="request-key-123456"
        )
        second = StripePaymentService.create_charge_intent(
            db_session, "stripe-user-001", 20, idempotency_key="request-key-123456"
        )
    assert first["transaction_id"] == second["transaction_id"]
    assert first["payment_intent_id"] == second["payment_intent_id"]
    assert db_session.query(Transaction).count() == 1
    assert create.call_args[1]["idempotency_key"] == "weight-bet-charge-request-key-123456"


def test_resume_pending_charge_is_owner_scoped_and_returns_client_secret(db_session, monkeypatch):
    monkeypatch.setattr(settings, "PAYMENT_PROVIDER", "stripe")
    monkeypatch.setattr(settings, "STRIPE_SECRET_KEY", "sk_test_realistic")
    transaction = Transaction(
        id="charge-resume-001", user_id="stripe-user-001", type=TransactionType.CHARGE,
        amount=15, status=TransactionStatus.PENDING, external_payment_id="pi_resume",
    )
    db_session.add(transaction)
    db_session.commit()
    intent = {
        "id": "pi_resume", "client_secret": "pi_resume_secret", "status": "requires_payment_method",
        "amount": 1500, "currency": "cny",
        "metadata": {"transaction_id": transaction.id, "user_id": "stripe-user-001"},
    }
    with patch("app.services.stripe_payment_service.stripe.PaymentIntent.retrieve", return_value=intent) as retrieve:
        result = StripePaymentService.resume_charge_intent(db_session, "stripe-user-001", transaction.id)
    assert result["client_secret"] == "pi_resume_secret"
    retrieve.assert_called_once_with("pi_resume")
    with pytest.raises(HTTPException) as error:
        StripePaymentService.resume_charge_intent(db_session, "another-user", transaction.id)
    assert error.value.status_code == 404


def test_resume_pending_charge_rejects_amount_or_currency_mismatch(db_session, monkeypatch):
    monkeypatch.setattr(settings, "PAYMENT_PROVIDER", "stripe")
    monkeypatch.setattr(settings, "STRIPE_SECRET_KEY", "sk_test_realistic")
    transaction = Transaction(
        id="charge-resume-mismatch", user_id="stripe-user-001", type=TransactionType.CHARGE,
        amount=15, status=TransactionStatus.PENDING, external_payment_id="pi_bad_resume",
    )
    db_session.add(transaction)
    db_session.commit()
    intent = {
        "id": "pi_bad_resume", "client_secret": "secret", "status": "requires_payment_method",
        "amount": 1400, "currency": "cny",
        "metadata": {"transaction_id": transaction.id, "user_id": "stripe-user-001"},
    }
    with patch("app.services.stripe_payment_service.stripe.PaymentIntent.retrieve", return_value=intent):
        with pytest.raises(HTTPException) as error:
            StripePaymentService.resume_charge_intent(db_session, "stripe-user-001", transaction.id)
    assert error.value.status_code == 400


def test_resume_canceled_payment_intent_closes_local_transaction(db_session, monkeypatch):
    monkeypatch.setattr(settings, "PAYMENT_PROVIDER", "stripe")
    monkeypatch.setattr(settings, "STRIPE_SECRET_KEY", "sk_test_realistic")
    transaction = Transaction(
        id="charge-resume-canceled", user_id="stripe-user-001", type=TransactionType.CHARGE,
        amount=15, status=TransactionStatus.PENDING, external_payment_id="pi_canceled",
    )
    db_session.add(transaction)
    db_session.commit()
    intent = {
        "id": "pi_canceled", "client_secret": None, "status": "canceled",
        "amount": 1500, "currency": "cny",
        "metadata": {"transaction_id": transaction.id, "user_id": "stripe-user-001"},
    }
    with patch("app.services.stripe_payment_service.stripe.PaymentIntent.retrieve", return_value=intent):
        result = StripePaymentService.resume_charge_intent(db_session, "stripe-user-001", transaction.id)
    assert result["status"] == "canceled"
    assert result["client_secret"] is None
    assert db_session.get(Transaction, transaction.id).status == TransactionStatus.FAILED


def test_create_intent_rejects_idempotency_key_used_by_another_user(db_session, monkeypatch):
    monkeypatch.setattr(settings, "PAYMENT_PROVIDER", "stripe")
    monkeypatch.setattr(settings, "STRIPE_SECRET_KEY", "sk_test_realistic")
    other_user = User(
        id="stripe-user-002", email="stripe2@example.com", password_hash="hash",
        nickname="Stripe User 2", gender=Gender.OTHER, age=30, height=170,
        current_weight=70,
    )
    db_session.add(other_user)
    db_session.add(Balance(user_id=other_user.id, available_balance=0, frozen_balance=0))
    db_session.commit()
    fake_intent = type("Intent", (), {
        "id": "pi_first", "client_secret": "secret_first", "status": "requires_action"
    })()
    with patch("app.services.stripe_payment_service.stripe.PaymentIntent.create", return_value=fake_intent) as create:
        StripePaymentService.create_charge_intent(
            db_session, "stripe-user-001", 20, idempotency_key="request-key-shared"
        )
        with pytest.raises(HTTPException) as error:
            StripePaymentService.create_charge_intent(
                db_session, "stripe-user-002", 20, idempotency_key="request-key-shared"
            )
    assert error.value.status_code == 409
    assert "其他用户" in error.value.detail
    assert create.call_count == 1
    assert db_session.query(Transaction).count() == 1


def test_create_setup_intent_does_not_receive_raw_card_data(db_session, monkeypatch):
    monkeypatch.setattr(settings, "PAYMENT_PROVIDER", "stripe")
    monkeypatch.setattr(settings, "STRIPE_SECRET_KEY", "sk_test_realistic")
    fake_intent = type("SetupIntent", (), {
        "id": "seti_123", "client_secret": "seti_secret_123", "status": "requires_payment_method"
    })()
    with patch("app.services.stripe_payment_service.stripe.SetupIntent.create", return_value=fake_intent) as create:
        result = StripePaymentService.create_setup_intent(db_session, "stripe-user-001")
    assert result == {
        "setup_intent_id": "seti_123",
        "client_secret": "seti_secret_123",
        "status": "requires_payment_method",
    }
    assert create.call_args[1]["payment_method_types"] == ["card"]
    assert "card_number" not in create.call_args[1]
    assert "cvv" not in create.call_args[1]


def test_setup_intent_webhook_binds_verified_stripe_payment_method(db_session, monkeypatch):
    monkeypatch.setattr(settings, "STRIPE_WEBHOOK_SECRET", "whsec_realistic")
    event = {
        "type": "setup_intent.succeeded",
        "data": {"object": {
            "id": "seti_123",
            "payment_method": "pm_real_123",
            "metadata": {"user_id": "stripe-user-001"},
        }},
    }
    with patch("app.services.stripe_payment_service.stripe.Webhook.construct_event", return_value=event):
        result = StripePaymentService.handle_webhook(db_session, b"payload", "signature")
    assert result["status"] == "completed"
    assert db_session.query(User).one().payment_method_id == "pm_real_123"


def test_webhook_rejects_amount_mismatch(db_session, monkeypatch):
    monkeypatch.setattr(settings, "STRIPE_WEBHOOK_SECRET", "whsec_realistic")
    transaction = Transaction(
        id="charge-tx-mismatch", user_id="stripe-user-001", type=TransactionType.CHARGE,
        amount=20.0, status=TransactionStatus.PENDING, external_payment_id="pi_mismatch",
    )
    db_session.add(transaction)
    db_session.commit()
    event = {
        "type": "payment_intent.succeeded",
        "data": {"object": {
            "id": "pi_mismatch",
            "metadata": {"transaction_id": transaction.id, "user_id": transaction.user_id},
            "amount_received": 1900,
            "currency": "cny",
        }},
    }
    with patch("app.services.stripe_payment_service.stripe.Webhook.construct_event", return_value=event):
        with pytest.raises(HTTPException) as error:
            StripePaymentService.handle_webhook(db_session, b"payload", "signature")
    assert error.value.status_code == 400


def test_webhook_success_credits_once(db_session, monkeypatch):
    monkeypatch.setattr(settings, "STRIPE_WEBHOOK_SECRET", "whsec_realistic")
    transaction = Transaction(
        id="charge-tx-001", user_id="stripe-user-001", type=TransactionType.CHARGE,
        amount=20.0, status=TransactionStatus.PENDING, external_payment_id="pi_charge_001",
    )
    db_session.add(transaction)
    db_session.commit()
    event = {
        "type": "payment_intent.succeeded",
        "data": {"object": {
            "id": "pi_charge_001",
            "metadata": {"transaction_id": transaction.id, "user_id": transaction.user_id},
            "amount_received": 2000,
            "currency": "cny",
        }},
    }
    with patch("app.services.stripe_payment_service.stripe.Webhook.construct_event", return_value=event):
        first = StripePaymentService.handle_webhook(db_session, b"payload", "signature")
        second = StripePaymentService.handle_webhook(db_session, b"payload", "signature")
    balance = db_session.query(Balance).one()
    assert first["status"] == "completed"
    assert second["idempotent"] is True
    assert balance.available_balance == 20.0
    assert db_session.query(Transaction).one().status == TransactionStatus.COMPLETED
    assert db_session.query(GrowthEvent).filter(
        GrowthEvent.user_id == "stripe-user-001",
        GrowthEvent.event_name == "first_charge",
    ).count() == 1


def test_webhook_accepts_real_stripe_signature_and_credits_once(db_session, monkeypatch):
    """使用 Stripe SDK 的真实签名格式，验证 Webhook 验签与业务处理的连接。"""
    secret = "whsec_realistic"
    monkeypatch.setattr(settings, "STRIPE_WEBHOOK_SECRET", secret)
    transaction = Transaction(
        id="charge-tx-real-signature", user_id="stripe-user-001", type=TransactionType.CHARGE,
        amount=20.0, status=TransactionStatus.PENDING, external_payment_id="pi_real_signature",
    )
    db_session.add(transaction)
    db_session.commit()
    payload = json.dumps({
        "id": "evt_real_signature",
        "object": "event",
        "type": "payment_intent.succeeded",
        "data": {"object": {
            "id": "pi_real_signature",
            "metadata": {"transaction_id": transaction.id, "user_id": transaction.user_id},
            "amount_received": 2000,
            "currency": "cny",
        }},
    }, separators=(",", ":")).encode()
    timestamp = int(time.time())
    signed_payload = f"{timestamp}.".encode() + payload
    digest = hmac.new(secret.encode(), signed_payload, hashlib.sha256).hexdigest()
    signature = f"t={timestamp},v1={digest}"

    result = StripePaymentService.handle_webhook(db_session, payload, signature)

    assert result["status"] == "completed"
    assert db_session.query(Balance).one().available_balance == 20.0


def test_webhook_failure_does_not_credit(db_session, monkeypatch):
    monkeypatch.setattr(settings, "STRIPE_WEBHOOK_SECRET", "whsec_realistic")
    transaction = Transaction(
        id="charge-tx-002", user_id="stripe-user-001", type=TransactionType.CHARGE,
        amount=20.0, status=TransactionStatus.PENDING, external_payment_id="pi_charge_002",
    )
    db_session.add(transaction)
    db_session.commit()
    event = {
        "type": "payment_intent.payment_failed",
        "data": {"object": {
            "id": "pi_charge_002",
            "metadata": {"transaction_id": transaction.id, "user_id": transaction.user_id},
        }},
    }
    with patch("app.services.stripe_payment_service.stripe.Webhook.construct_event", return_value=event):
        result = StripePaymentService.handle_webhook(db_session, b"payload", "signature")
    assert result["status"] == "failed"
    assert db_session.query(Balance).one().available_balance == 0


def test_webhook_rejects_non_charge_transaction_without_changing_balance(db_session, monkeypatch):
    monkeypatch.setattr(settings, "STRIPE_WEBHOOK_SECRET", "whsec_realistic")
    transaction = Transaction(
        id="withdraw-as-charge", user_id="stripe-user-001", type=TransactionType.WITHDRAW,
        amount=-20.0, status=TransactionStatus.PENDING, external_payment_id="pi_wrong_type",
    )
    db_session.add(transaction)
    db_session.commit()
    event = {
        "type": "payment_intent.succeeded",
        "data": {"object": {
            "id": "pi_wrong_type",
            "metadata": {"transaction_id": transaction.id, "user_id": transaction.user_id},
            "amount_received": 2000,
            "currency": "cny",
        }},
    }
    with patch("app.services.stripe_payment_service.stripe.Webhook.construct_event", return_value=event):
        with pytest.raises(HTTPException) as error:
            StripePaymentService.handle_webhook(db_session, b"payload", "signature")
    assert error.value.status_code == 400
    assert db_session.query(Balance).one().available_balance == 0
    assert db_session.query(Transaction).one().status == TransactionStatus.PENDING


def test_refund_webhook_reconciles_pending_and_failed_with_reversal(db_session, monkeypatch):
    monkeypatch.setattr(settings, "STRIPE_WEBHOOK_SECRET", "whsec_realistic")
    db_session.add(BettingPlan(
        id="refund-webhook-plan", creator_id="stripe-user-001", status=PlanStatus.COMPLETED,
        bet_amount=20, start_date=datetime.utcnow(), end_date=datetime.utcnow(),
        creator_initial_weight=80, creator_target_weight=75, creator_target_weight_loss=5,
    ))
    db_session.add(Settlement(
        id="refund-webhook-settlement", plan_id="refund-webhook-plan", creator_achieved=True,
        participant_achieved=False, creator_final_weight=75, participant_final_weight=80,
        creator_weight_loss=5, participant_weight_loss=0, creator_amount=20,
        participant_amount=0, platform_fee=0,
    ))
    db_session.add(Dispute(
        id="refund-webhook-dispute", settlement_id="refund-webhook-settlement",
        user_id="stripe-user-001", reason="退款异步状态对账测试", status=DisputeStatus.RESOLVED,
        refund_amount=12, refund_transaction_id="refund-tx-webhook",
        refund_method="stripe_original", external_refund_id="re_webhook_001", refund_status="pending",
    ))
    db_session.add(Transaction(
        id="refund-tx-webhook", user_id="stripe-user-001", type=TransactionType.REFUND,
        amount=12, status=TransactionStatus.PENDING, external_payment_id="re_webhook_001",
    ))
    db_session.add(PlatformLedgerEntry(
        id="refund-ledger-out", dispute_id="refund-webhook-dispute", amount=-12,
        entry_type="dispute_refund",
    ))
    db_session.commit()
    pending = {"type": "refund.created", "data": {"object": {"id": "re_webhook_001", "status": "pending", "amount": 1200}}}
    failed = {"type": "refund.failed", "data": {"object": {"id": "re_webhook_001", "status": "failed", "amount": 1200}}}
    with patch("app.services.stripe_payment_service.stripe.Webhook.construct_event", return_value=pending):
        assert StripePaymentService.handle_webhook(db_session, b"payload", "signature")["status"] == "pending"
    with patch("app.services.stripe_payment_service.stripe.Webhook.construct_event", return_value=failed):
        assert StripePaymentService.handle_webhook(db_session, b"payload", "signature")["status"] == "failed"
        # Same failed event is idempotent and does not add a second reversal.
        StripePaymentService.handle_webhook(db_session, b"payload", "signature")
    assert db_session.query(Transaction).filter_by(id="refund-tx-webhook").one().status == TransactionStatus.FAILED
    assert db_session.query(PlatformLedgerEntry).filter_by(
        dispute_id="refund-webhook-dispute", entry_type="dispute_refund_reversal"
    ).count() == 1


def test_late_stripe_refund_event_cannot_overwrite_balance_fallback(db_session, monkeypatch):
    monkeypatch.setattr(settings, "STRIPE_WEBHOOK_SECRET", "whsec_realistic")
    dispute = Dispute(
        id="fallback-dispute", settlement_id="missing-settlement", user_id="stripe-user-001",
        reason="迟到事件不能覆盖补偿结果", status=DisputeStatus.RESOLVED,
        refund_amount=12, refund_transaction_id="balance-refund-final",
        refund_method="balance_credit", refund_status="succeeded",
        external_refund_id="re_old_failed",
    )
    # Only the refund transaction is needed to exercise the stale-event guard;
    # the relationship is never dereferenced in the webhook branch.
    db_session.add(dispute)
    db_session.add(Transaction(
        id="old-stripe-refund", user_id="stripe-user-001", type=TransactionType.REFUND,
        amount=12, status=TransactionStatus.FAILED, external_payment_id="re_old_failed",
    ))
    db_session.commit()
    event = {"type": "refund.failed", "data": {"object": {"id": "re_old_failed", "status": "failed", "amount": 1200}}}
    with patch("app.services.stripe_payment_service.stripe.Webhook.construct_event", return_value=event):
        result = StripePaymentService.handle_webhook(db_session, b"payload", "signature")
    assert result["stale"] is True
    assert db_session.query(Dispute).one().refund_status == "succeeded"


def test_stripe_mode_blocks_legacy_direct_money_endpoints(db_session, monkeypatch):
    monkeypatch.setattr(settings, "PAYMENT_PROVIDER", "stripe")
    with pytest.raises(HTTPException) as withdraw_error:
        withdraw(WithdrawRequest(amount=1, payment_method_id="pm_card_visa"), "stripe-user-001", db_session)
    with pytest.raises(HTTPException) as charge_error:
        charge(ChargeRequest(amount=1, paymentMethodId="pm_card_visa"), "stripe-user-001", db_session)
    assert withdraw_error.value.status_code == 503
    assert charge_error.value.status_code == 410
