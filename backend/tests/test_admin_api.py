"""后台管理 API 的权限、查询和更新边界测试。"""
from datetime import datetime, timedelta
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import (
    User, Gender, BettingPlan, PlanStatus, CheckIn, ReviewStatus,
    Settlement, Dispute, DisputeStatus,
    Transaction, TransactionType, TransactionStatus,
    Balance, AuditLog,
    PlatformLedgerEntry,
    GrowthEvent,
    AchievementShare,
    Invitation,
    InvitationStatus,
)
from app.utils.security import create_access_token, create_refresh_token, hash_password
from app.services.notification_service import NotificationService
from app.services.betting_plan_service import BettingPlanService
from app.services.stripe_payment_service import StripePaymentService
from app.redis_client import get_redis
from app.schemas.dispute import DisputeCreate


engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_db():
    db = Session()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture()
def admin_context():
    redis = get_redis()
    for key in redis.scan_iter(match="rate_limit:*"):
        redis.delete(key)
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    app.dependency_overrides[get_db] = override_db
    db = Session()
    admin = User(
        id="admin-user",
        email="admin@example.com",
        password_hash=hash_password("secret"),
        nickname="运营管理员",
        gender=Gender.OTHER,
        age=30,
        height=170,
        current_weight=65,
        role="admin",
    )
    member = User(
        id="member-user",
        email="member@example.com",
        password_hash=hash_password("secret"),
        nickname="普通用户",
        gender=Gender.OTHER,
        age=25,
        height=170,
        current_weight=70,
        role="user",
    )
    db.add_all([admin, member])
    db.commit()
    admin_id = admin.id
    member_id = member.id
    db.close()
    client = TestClient(app)
    yield {
        "client": client,
        "admin": {"Authorization": f"Bearer {create_access_token({'sub': admin_id})}"},
        "member": {"Authorization": f"Bearer {create_access_token({'sub': member_id})}"},
    }
    client.close()
    app.dependency_overrides.pop(get_db, None)
    Base.metadata.drop_all(bind=engine)


def test_all_admin_reads_require_admin_role(admin_context):
    client = admin_context["client"]
    headers = admin_context["member"]
    for path in (
        "/api/admin/dashboard",
        "/api/admin/users",
        "/api/admin/plans",
        "/api/admin/invitations",
        "/api/admin/check-ins/pending",
        "/api/admin/disputes",
        "/api/admin/settlements",
        "/api/admin/transactions",
        "/api/admin/payouts/pending",
        "/api/admin/balances",
        "/api/admin/audit-logs",
        "/api/admin/platform-fees",
    ):
        response = client.get(path, headers=headers)
        assert response.status_code == 403, path


def test_admin_can_filter_invitation_delivery_status(admin_context):
    db = Session()
    plan = BettingPlan(
        id="admin-invite-plan", creator_id="member-user", status=PlanStatus.PENDING,
        bet_amount=20, start_date=datetime.utcnow(), end_date=datetime.utcnow() + timedelta(days=7),
        creator_initial_weight=80, creator_target_weight=75, creator_target_weight_loss=5,
    )
    db.add(plan)
    db.flush()
    db.add(Invitation(
        id="admin-invite-record", plan_id=plan.id, inviter_id="member-user",
        invitee_email="new@example.com", invite_token="admin-invite-token",
        expires_at=datetime.utcnow() + timedelta(days=7), status=InvitationStatus.PENDING,
        delivery_status="pending_delivery",
    ))
    db.commit()
    db.close()

    response = admin_context["client"].get(
        "/api/admin/invitations?delivery_status=pending_delivery",
        headers=admin_context["admin"],
    )
    assert response.status_code == 200
    assert response.json()[0]["delivery_status"] == "pending_delivery"


def test_admin_user_queue_returns_second_page(admin_context):
    client = admin_context["client"]
    headers = admin_context["admin"]
    db = Session()
    for index in range(51):
        db.add(User(
            id=f"page-user-{index:03d}",
            email=f"page-{index:03d}@example.com",
            password_hash="hash",
            nickname=f"分页用户 {index}",
            gender=Gender.OTHER,
            age=30,
            height=170,
            current_weight=70,
            role="user",
        ))
    db.commit()
    db.close()

    first_page = client.get("/api/admin/users?limit=50&offset=0", headers=headers)
    second_page = client.get("/api/admin/users?limit=50&offset=50", headers=headers)

    assert first_page.status_code == 200
    assert second_page.status_code == 200
    first_ids = {item["id"] for item in first_page.json()}
    second_ids = {item["id"] for item in second_page.json()}
    assert len(first_ids) == 50
    assert len(second_ids) == 3
    assert first_ids.isdisjoint(second_ids)


def test_manual_notification_send_requires_admin_role(admin_context):
    response = admin_context["client"].post(
        "/api/notifications/send",
        headers=admin_context["member"],
        json={
            "user_id": "member-user",
            "notification_type": "plan_invitation",
            "title": "测试",
            "body": "测试消息",
        },
    )
    assert response.status_code == 403


def test_admin_can_send_manual_notification(admin_context, monkeypatch):
    def fake_send_notification(db, request):
        assert request.user_id == "member-user"
        assert request.title == "测试通知"
        return {"success": True, "message": "通知已发送", "failed_tokens": []}

    monkeypatch.setattr(NotificationService, "send_notification", fake_send_notification)
    response = admin_context["client"].post(
        "/api/notifications/send",
        headers=admin_context["admin"],
        json={
            "user_id": "member-user",
            "notification_type": "dispute_submitted",
            "title": "测试通知",
            "body": "请查看处理结果",
        },
    )
    assert response.status_code == 200
    assert response.json()["success"] is True


def test_admin_rejects_refresh_and_invalid_tokens(admin_context):
    client = admin_context["client"]
    refresh_headers = {
        "Authorization": f"Bearer {create_refresh_token({'sub': 'admin-user'})}"
    }
    assert client.get("/api/admin/dashboard", headers=refresh_headers).status_code == 401
    assert client.get(
        "/api/admin/dashboard",
        headers={"Authorization": "Bearer tampered-token"},
    ).status_code == 401


def test_admin_dashboard_and_dispute_queue_flag_overdue_cases(admin_context):
    db = Session()
    db.add_all([
        Dispute(
            id="overdue-dispute",
            settlement_id="settlement-overdue",
            user_id="member-user",
            reason="这是一个已经超过处理时限的投诉",
            status=DisputeStatus.PENDING,
            review_due_at=datetime.utcnow() - timedelta(minutes=1),
        ),
        Dispute(
            id="future-dispute",
            settlement_id="settlement-future",
            user_id="member-user",
            reason="这是一个尚未超过处理时限的投诉",
            status=DisputeStatus.UNDER_REVIEW,
            review_due_at=datetime.utcnow() + timedelta(hours=1),
        ),
    ])
    db.commit()
    db.close()

    client = admin_context["client"]
    headers = admin_context["admin"]
    dashboard = client.get("/api/admin/dashboard", headers=headers)
    assert dashboard.status_code == 200
    assert dashboard.json()["overdue_disputes"] == 1

    queue = client.get("/api/admin/disputes", headers=headers)
    assert queue.status_code == 200
    by_id = {item["id"]: item for item in queue.json()}
    assert by_id["overdue-dispute"]["is_overdue"] is True
    assert by_id["future-dispute"]["is_overdue"] is False


def test_dispute_reason_rejects_whitespace_only_content():
    with pytest.raises(ValueError):
        DisputeCreate(reason="          ")

    request = DisputeCreate(reason="  结算金额与页面展示不一致  ")
    assert request.reason == "结算金额与页面展示不一致"


def test_demoted_admin_loses_access_without_reissuing_token(admin_context):
    db = Session()
    db.query(User).filter(User.id == "admin-user").update({"role": "user"})
    db.commit()
    db.close()
    response = admin_context["client"].get(
        "/api/admin/dashboard",
        headers=admin_context["admin"],
    )
    assert response.status_code == 403


def test_admin_can_read_all_business_queues(admin_context):
    client = admin_context["client"]
    headers = admin_context["admin"]
    assert client.get("/api/admin/dashboard", headers=headers).status_code == 200
    assert client.get("/api/admin/users?q=admin&limit=1", headers=headers).json()[0]["role"] == "admin"
    assert client.get("/api/admin/plans?status=active", headers=headers).status_code == 200
    assert client.get("/api/admin/check-ins/pending?limit=1", headers=headers).status_code == 200
    assert client.get("/api/admin/disputes?status=pending", headers=headers).status_code == 200
    assert client.get("/api/admin/settlements?limit=1", headers=headers).status_code == 200
    assert client.get("/api/admin/transactions?limit=1", headers=headers).status_code == 200
    assert client.get("/api/admin/orders?limit=1", headers=headers).status_code == 200
    assert client.get("/api/admin/payouts/pending?limit=1", headers=headers).status_code == 200
    assert client.get("/api/admin/balances?limit=1", headers=headers).status_code == 200
    assert client.get("/api/admin/audit-logs?limit=1", headers=headers).status_code == 200
    assert client.get("/api/admin/platform-fees?limit=1", headers=headers).status_code == 200


def test_admin_sees_retryable_payout_queue(admin_context):
    db = Session()
    db.add(Transaction(
        id="pending-payout-admin-test",
        user_id="member-user",
        type=TransactionType.WITHDRAW,
        amount=-25,
        status=TransactionStatus.PENDING,
        external_transfer_id="tr_admin_test",
    ))
    db.commit()
    db.close()

    client = admin_context["client"]
    headers = admin_context["admin"]
    dashboard = client.get("/api/admin/dashboard", headers=headers).json()
    assert dashboard["pending_payouts"] == 1
    pending = client.get("/api/admin/payouts/pending", headers=headers)
    assert pending.status_code == 200
    assert pending.json()[0]["external_transfer_id"] == "tr_admin_test"
    transactions = client.get("/api/admin/transactions", headers=headers).json()
    row = next(item for item in transactions if item["id"] == "pending-payout-admin-test")
    assert row["retryable_payout"] is True
    orders = client.get(
        "/api/admin/orders?type=withdraw&status=pending&external_id=tr_admin_test",
        headers=headers,
    )
    assert orders.status_code == 200
    assert orders.json()[0]["order_id"] == "pending-payout-admin-test"
    assert orders.json()[0]["user_email"] == "member@example.com"
    assert orders.json()[0]["stage"] == "payout_pending"
    filtered = client.get(
        "/api/admin/orders?stage=payout_pending",
        headers=headers,
    )
    assert filtered.status_code == 200
    assert [item["order_id"] for item in filtered.json()] == ["pending-payout-admin-test"]
    assert client.get("/api/admin/orders?stage=unknown", headers=headers).status_code == 422


def test_admin_query_validation_and_missing_resources(admin_context):
    client = admin_context["client"]
    headers = admin_context["admin"]
    assert client.get("/api/admin/users?limit=0", headers=headers).status_code == 422
    assert client.get("/api/admin/plans?status=unknown", headers=headers).status_code == 422
    assert client.patch(
        "/api/admin/check-ins/missing/review",
        json={"review_status": "approved"},
        headers=headers,
    ).status_code == 404
    assert client.patch(
        "/api/admin/disputes/missing",
        json={"status": "resolved"},
        headers=headers,
    ).status_code == 404


def test_admin_page_csp_allows_its_same_origin_inline_assets(admin_context):
    response = admin_context["client"].get("/admin/")
    assert response.status_code == 200
    csp = response.headers["content-security-policy"]
    assert "script-src 'self' 'unsafe-inline'" in csp
    assert "style-src 'self' 'unsafe-inline'" in csp
    assert "sessionStorage" in response.text
    assert "localStorage.setItem('wb_admin_token'" not in response.text


def test_admin_page_persists_refresh_token_and_revokes_it_on_logout(admin_context):
    response = admin_context["client"].get("/admin/")

    assert response.status_code == 200
    assert "wb_admin_refresh_token" in response.text
    assert "fetch('/api/auth/logout'" in response.text
    assert "refresh_token:refreshToken" in response.text


    assert "const PAGE_SIZE=50" in response.text
    assert "pageState.users" in response.text
    assert "pageState.finance" in response.text
    assert "/payouts/" in response.text
    assert "reconcilePayout" in response.text
    assert "/reconcile" in response.text
    assert "notifications" in response.text
    assert "/api/notifications/send" in response.text
    assert "notification-user-id" in response.text
    assert "value=\"dispute_updated\"" in response.text
    assert "/platform-fees" in response.text
    assert "platform-fees-table" in response.text
    assert "x.settlement_id||x.dispute_id" in response.text


def test_admin_page_refreshes_expired_access_token_before_logging_out(admin_context):
    response = admin_context["client"].get("/admin/")

    assert "refreshAdminToken" in response.text
    assert "refreshInFlight" in response.text
    assert "if(refreshInFlight)return refreshInFlight" in response.text
    assert "api(path,options,true)" in response.text
    assert "sessionStorage.setItem('wb_admin_refresh_token',state.refreshToken)" in response.text


def test_admin_update_endpoints_require_admin_role(admin_context):
    client = admin_context["client"]
    response = client.patch(
        "/api/admin/disputes/missing",
        json={"status": "resolved"},
        headers=admin_context["member"],
    )
    assert response.status_code == 403


def test_admin_review_and_dispute_state_boundaries(admin_context, monkeypatch):
    db = Session()
    plan_id = str(uuid.uuid4())
    settlement_id = str(uuid.uuid4())
    check_in_id = str(uuid.uuid4())
    dispute_id = str(uuid.uuid4())
    db.add(BettingPlan(
        id=plan_id,
        creator_id="admin-user",
        participant_id="member-user",
        status=PlanStatus.ACTIVE,
        bet_amount=10,
        start_date=datetime.utcnow() - timedelta(days=2),
        end_date=datetime.utcnow() + timedelta(days=2),
        creator_initial_weight=80,
        creator_target_weight=75,
        creator_target_weight_loss=5,
        participant_initial_weight=80,
        participant_target_weight=75,
        participant_target_weight_loss=5,
    ))
    db.add(CheckIn(
        id=check_in_id,
        user_id="member-user",
        plan_id=plan_id,
        weight=79,
        check_in_date=datetime.utcnow().date(),
        review_status=ReviewStatus.APPROVED,
    ))
    db.add(Settlement(
        id=settlement_id,
        plan_id=plan_id,
        creator_achieved=True,
        participant_achieved=False,
        creator_final_weight=75,
        participant_final_weight=80,
        creator_weight_loss=5,
        participant_weight_loss=0,
        creator_amount=20,
        participant_amount=0,
        platform_fee=0,
    ))
    db.add(Dispute(
        id=dispute_id,
        settlement_id=settlement_id,
        user_id="member-user",
        reason="测试争议",
        status=DisputeStatus.PENDING,
    ))
    db.commit()
    db.close()

    client = admin_context["client"]
    headers = admin_context["admin"]
    def fail_notification(*args, **kwargs):
        raise RuntimeError("push provider unavailable")

    monkeypatch.setattr(
        NotificationService,
        "send_dispute_status_notification",
        fail_notification,
    )
    assert client.patch(
        f"/api/admin/check-ins/{check_in_id}/review",
        json={"review_status": "rejected"},
        headers=headers,
    ).status_code == 409
    assert client.patch(
        f"/api/admin/disputes/{dispute_id}",
        json={"status": "under_review"},
        headers=headers,
    ).status_code == 200
    assert client.patch(
        f"/api/admin/disputes/{dispute_id}",
        json={"status": "resolved", "admin_notes": "已核实"},
        headers=headers,
    ).status_code == 200
    assert client.patch(
        f"/api/admin/disputes/{dispute_id}",
        json={"status": "pending"},
        headers=headers,
    ).status_code == 409


def test_growth_events_are_attributed_and_visible_to_admin(admin_context):
    client = admin_context["client"]
    response = client.post(
        "/api/growth/public-events",
        json={
            "event_name": "landing_viewed",
            "source": "wechat",
            "campaign": "winter-challenge",
            "anonymous_id": "anon-1",
            "referral_code": "forged-token",
        },
    )
    assert response.status_code == 200
    summary = client.get(
        "/api/admin/growth/summary?days=30",
        headers=admin_context["admin"],
    )
    assert summary.status_code == 200
    assert {"event_name": "landing_viewed", "source": "wechat", "count": 1} in summary.json()["events"]
    db = Session()
    public_event = db.query(GrowthEvent).filter(
        GrowthEvent.event_name == "landing_viewed",
        GrowthEvent.anonymous_id == "anon-1",
    ).one()
    assert public_event.referral_code is None
    assert public_event.campaign == "winter-challenge"
    db.close()


def _seed_resolved_dispute():
    db = Session()
    plan_id, settlement_id, dispute_id = "refund-plan", "refund-settlement", "refund-dispute"
    db.add(Balance(user_id="member-user", available_balance=5, frozen_balance=0))
    db.add(BettingPlan(
        id=plan_id, creator_id="member-user", status=PlanStatus.COMPLETED,
        bet_amount=20, start_date=datetime.utcnow(), end_date=datetime.utcnow() + timedelta(days=7),
        creator_initial_weight=80, creator_target_weight=75, creator_target_weight_loss=5,
    ))
    db.add(Settlement(
        id=settlement_id, plan_id=plan_id, creator_achieved=True, participant_achieved=False,
        creator_final_weight=75, participant_final_weight=80, creator_weight_loss=5,
        participant_weight_loss=0, creator_amount=20, participant_amount=0, platform_fee=0,
    ))
    db.add(Dispute(
        id=dispute_id, settlement_id=settlement_id, user_id="member-user",
        reason="资金扣除与结算结果不一致", status=DisputeStatus.RESOLVED,
    ))
    db.commit()
    db.close()
    return dispute_id


def test_admin_refund_is_atomic_audited_and_idempotent(admin_context, monkeypatch):
    dispute_id = _seed_resolved_dispute()
    monkeypatch.setattr(NotificationService, "send_dispute_status_notification", lambda *args, **kwargs: None)
    client, headers = admin_context["client"], admin_context["admin"]
    response = client.post(
        f"/api/admin/disputes/{dispute_id}/refund",
        json={"amount": 12.345, "reason": "核实后补偿用户的结算差额"},
        headers=headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "refunded"
    assert body["amount"] == 12.35

    db = Session()
    balance = db.query(Balance).filter_by(user_id="member-user").one()
    assert balance.available_balance == 17.35
    refunds = db.query(Transaction).filter(Transaction.type == TransactionType.REFUND).all()
    assert len(refunds) == 1
    assert db.query(AuditLog).filter_by(action="admin.refund_dispute").count() == 1
    ledger = db.query(PlatformLedgerEntry).filter_by(dispute_id=dispute_id).one()
    assert ledger.entry_type == "dispute_compensation"
    assert ledger.amount == -12.35
    db.close()

    fees = client.get("/api/admin/platform-fees", headers=headers)
    assert fees.status_code == 200
    assert any(row["dispute_id"] == dispute_id and row["amount"] == -12.35 for row in fees.json())

    duplicate = client.post(
        f"/api/admin/disputes/{dispute_id}/refund",
        json={"amount": 99, "reason": "重复点击不应该再次入账"},
        headers=headers,
    )
    assert duplicate.status_code == 200
    assert duplicate.json()["status"] == "already_refunded"
    db = Session()
    assert db.query(Transaction).filter(Transaction.type == TransactionType.REFUND).count() == 1
    assert db.query(Balance).filter_by(user_id="member-user").one().available_balance == 17.35
    db.close()


def test_admin_refund_cannot_exceed_plan_stake(admin_context, monkeypatch):
    dispute_id = _seed_resolved_dispute()
    monkeypatch.setattr(NotificationService, "send_dispute_status_notification", lambda *args, **kwargs: None)
    response = admin_context["client"].post(
        f"/api/admin/disputes/{dispute_id}/refund",
        json={"amount": 20.01, "reason": "不能超过该计划单个用户实际投入的金额"},
        headers=admin_context["admin"],
    )
    assert response.status_code == 422
    assert "计划赌金" in response.json()["detail"]


def test_dispute_refund_requires_resolved_and_admin(admin_context):
    db = Session()
    db.add(Balance(user_id="member-user", available_balance=0, frozen_balance=0))
    db.add(BettingPlan(
        id="pending-refund-plan", creator_id="member-user", status=PlanStatus.COMPLETED,
        bet_amount=20, start_date=datetime.utcnow(), end_date=datetime.utcnow() + timedelta(days=7),
        creator_initial_weight=80, creator_target_weight=75, creator_target_weight_loss=5,
    ))
    db.add(Settlement(id="pending-refund-settlement", plan_id="pending-refund-plan", creator_achieved=True,
                      participant_achieved=False, creator_final_weight=75, participant_final_weight=80,
                      creator_weight_loss=5, participant_weight_loss=0, creator_amount=20,
                      participant_amount=0, platform_fee=0))
    db.add(Dispute(id="pending-refund-dispute", settlement_id="pending-refund-settlement",
                   user_id="member-user", reason="待审核退款测试", status=DisputeStatus.PENDING))
    db.commit(); db.close()
    client = admin_context["client"]
    payload = {"amount": 10, "reason": "这是一个足够长的退款测试理由"}
    assert client.post("/api/admin/disputes/pending-refund-dispute/refund", json=payload,
                       headers=admin_context["admin"]).status_code == 409
    assert client.post("/api/admin/disputes/pending-refund-dispute/refund", json=payload,
                       headers=admin_context["member"]).status_code == 403


def test_stripe_original_refund_is_bound_to_completed_charge_and_does_not_credit_balance(admin_context, monkeypatch):
    dispute_id = _seed_resolved_dispute()
    db = Session()
    db.add(Transaction(
        id="source-charge-001", user_id="member-user", type=TransactionType.CHARGE,
        amount=30, status=TransactionStatus.COMPLETED, external_payment_id="pi_source_001",
    ))
    db.commit(); db.close()
    calls = []
    monkeypatch.setattr(
        StripePaymentService, "create_refund",
        lambda payment_intent_id, amount, idempotency_key: calls.append(
            (payment_intent_id, amount, idempotency_key)
        ) or {"id": "re_001", "status": "succeeded", "amount": amount},
    )
    response = admin_context["client"].post(
        f"/api/admin/disputes/{dispute_id}/refund",
        json={"amount": 12, "reason": "按原充值订单退回争议金额", "method": "stripe_original",
              "source_transaction_id": "source-charge-001"},
        headers=admin_context["admin"],
    )
    assert response.status_code == 200
    assert response.json()["refund_id"] == "re_001"
    assert calls == [("pi_source_001", 12.0, f"admin-dispute-refund:{dispute_id}")]
    db = Session()
    assert db.query(Balance).filter_by(user_id="member-user").one().available_balance == 5
    refund = db.query(Transaction).filter(Transaction.external_payment_id == "re_001").one()
    assert refund.status == TransactionStatus.COMPLETED
    dispute = db.query(Dispute).filter_by(id=dispute_id).one()
    assert dispute.refund_method == "stripe_original"
    assert dispute.external_refund_id == "re_001"
    db.close()


def test_stripe_original_refund_requires_source_transaction(admin_context, monkeypatch):
    dispute_id = _seed_resolved_dispute()
    monkeypatch.setattr(StripePaymentService, "create_refund", lambda *args: pytest.fail("must not call Stripe"))
    response = admin_context["client"].post(
        f"/api/admin/disputes/{dispute_id}/refund",
        json={"amount": 12, "reason": "原路退款必须绑定真实充值订单", "method": "stripe_original"},
        headers=admin_context["admin"],
    )
    assert response.status_code == 422


def test_failed_stripe_refund_can_fallback_to_one_time_balance_compensation(admin_context):
    dispute_id = _seed_resolved_dispute()
    db = Session()
    dispute = db.query(Dispute).filter_by(id=dispute_id).one()
    dispute.refund_amount = 12
    dispute.refund_transaction_id = "failed-external-refund-tx"
    dispute.refund_method = "stripe_original"
    dispute.external_refund_id = "re_failed_001"
    dispute.refund_status = "failed"
    db.add(Transaction(
        id="failed-external-refund-tx", user_id="member-user", type=TransactionType.REFUND,
        amount=12, status=TransactionStatus.FAILED, external_payment_id="re_failed_001",
        related_plan_id="refund-plan", idempotency_key=f"admin-dispute-refund:{dispute_id}",
    ))
    db.add(PlatformLedgerEntry(
        id="failed-refund-ledger", dispute_id=dispute_id, amount=-12, entry_type="dispute_refund",
    ))
    db.add(PlatformLedgerEntry(
        id="failed-refund-reversal", dispute_id=dispute_id, amount=12,
        entry_type="dispute_refund_reversal",
    ))
    db.commit(); db.close()
    response = admin_context["client"].post(
        f"/api/admin/disputes/{dispute_id}/refund",
        json={"amount": 12, "reason": "Stripe 原路退款失败后改为站内补偿", "method": "balance_credit"},
        headers=admin_context["admin"],
    )
    assert response.status_code == 200
    db = Session()
    assert db.query(Balance).filter_by(user_id="member-user").one().available_balance == 17
    assert db.query(Transaction).filter(
        Transaction.user_id == "member-user", Transaction.type == TransactionType.REFUND,
        Transaction.status == TransactionStatus.COMPLETED,
    ).count() == 1
    final = db.query(Dispute).filter_by(id=dispute_id).one()
    assert final.refund_method == "balance_credit"
    assert final.refund_status == "succeeded"
    db.close()


def test_pending_stripe_refund_cannot_be_replaced_by_balance_compensation(admin_context):
    dispute_id = _seed_resolved_dispute()
    db = Session()
    dispute = db.query(Dispute).filter_by(id=dispute_id).one()
    dispute.refund_amount = 12
    dispute.refund_transaction_id = "pending-external-refund-tx"
    dispute.refund_method = "stripe_original"
    dispute.external_refund_id = "re_pending_001"
    dispute.refund_status = "pending"
    db.add(Transaction(
        id="pending-external-refund-tx", user_id="member-user", type=TransactionType.REFUND,
        amount=12, status=TransactionStatus.PENDING, external_payment_id="re_pending_001",
        related_plan_id="refund-plan", idempotency_key=f"admin-dispute-refund:{dispute_id}",
    ))
    db.commit(); db.close()

    response = admin_context["client"].post(
        f"/api/admin/disputes/{dispute_id}/refund",
        json={"amount": 12, "reason": "原路退款仍在处理中，不能重复补偿", "method": "balance_credit"},
        headers=admin_context["admin"],
    )
    assert response.status_code == 409
    assert "处理中" in response.json()["detail"]


def test_growth_event_endpoints_reject_client_owned_business_events(admin_context):
    client = admin_context["client"]
    for event_name in ("first_charge", "invite_sent", "invite_accepted", "first_plan_joined"):
        assert client.post(
            "/api/growth/events",
            headers=admin_context["member"],
            json={"event_name": event_name},
        ).status_code == 403
    assert client.post(
        "/api/growth/public-events",
        json={
            "event_name": "support_clicked",
            "referral_code": "not-a-real-share",
            "anonymous_id": "visitor-1234",
        },
    ).status_code == 403


def test_admin_can_filter_growth_event_samples(admin_context):
    client = admin_context["client"]
    db = Session()
    db.add(GrowthEvent(
        id=str(uuid.uuid4()), event_name="register_started", source="ios_register",
        referral_code="sample-token", anonymous_id="sample-visitor", event_metadata={"screen": "register"},
    ))
    db.commit()
    db.close()
    response = client.get(
        "/api/admin/growth/events?event_name=register_started&source=ios_register&referral_code=sample-token",
        headers=admin_context["admin"],
    )
    assert response.status_code == 200
    assert response.json()[0]["anonymous_id"] == "sample-visitor"
    assert response.json()[0]["metadata"] == {"screen": "register"}


def test_first_plan_growth_event_ignores_participation_and_request_referral(admin_context, monkeypatch):
    client = admin_context["client"]
    db = Session()
    db.add(BettingPlan(
        id="participation-only-plan", creator_id="admin-user", participant_id="member-user",
        status=PlanStatus.ACTIVE, bet_amount=20,
        start_date=datetime.utcnow(), end_date=datetime.utcnow() + timedelta(days=30),
        creator_initial_weight=80, creator_target_weight=75, creator_target_weight_loss=5,
    ))
    db.commit()
    db.close()


    def fake_create(db, creator_id, request):
        plan = BettingPlan(
            id=str(uuid.uuid4()), creator_id=creator_id, status=PlanStatus.PENDING, bet_amount=request.bet_amount,
            start_date=request.start_date, end_date=request.end_date, description=request.description,
            creator_initial_weight=request.initial_weight, creator_target_weight=request.target_weight,
            creator_target_weight_loss=request.initial_weight - request.target_weight,
        )
        db.add(plan)
        db.flush()
        return plan

    monkeypatch.setattr(BettingPlanService, "create_plan", staticmethod(fake_create))
    response = client.post(
        "/api/betting-plans",
        headers=admin_context["member"],
        json={
            "bet_amount": 20, "start_date": "2026-12-03T00:00:00", "end_date": "2026-12-20T00:00:00",
            "initial_weight": 80, "target_weight": 75, "referral_code": "forged-token",
        },
    )
    assert response.status_code == 201
    db = Session()
    event = db.query(GrowthEvent).filter(
        GrowthEvent.event_name == "first_plan_created", GrowthEvent.user_id == "member-user"
    ).one()
    assert event.referral_code is None
    db.close()


def test_native_create_plan_invitation_records_sent_event(admin_context, monkeypatch):
    client = admin_context["client"]

    def fake_create(db, creator_id, request):
        plan = BettingPlan(
            id=str(uuid.uuid4()), creator_id=creator_id, status=PlanStatus.PENDING,
            bet_amount=request.bet_amount, start_date=request.start_date, end_date=request.end_date,
            description=request.description, creator_initial_weight=request.initial_weight,
            creator_target_weight=request.target_weight,
            creator_target_weight_loss=request.initial_weight - request.target_weight,
        )
        db.add(plan)
        db.flush()
        db.add(Invitation(
            id=str(uuid.uuid4()), plan_id=plan.id, inviter_id=creator_id,
            invitee_email="admin@example.com", invitee_id="admin-user",
            invite_token="native-invite-token", expires_at=datetime.utcnow() + timedelta(days=7),
            status=InvitationStatus.PENDING,
        ))
        db.flush()
        return plan

    monkeypatch.setattr(BettingPlanService, "create_plan", staticmethod(fake_create))
    response = client.post(
        "/api/betting-plans",
        headers=admin_context["member"],
        json={
            "bet_amount": 20, "start_date": "2026-12-03T00:00:00", "end_date": "2026-12-20T00:00:00",
            "initial_weight": 80, "target_weight": 75, "invitee_id": "admin-user",
        },
    )

    assert response.status_code == 201
    db = Session()
    event = db.query(GrowthEvent).filter(
        GrowthEvent.event_name == "invite_sent",
        GrowthEvent.user_id == "member-user",
    ).one()
    assert event.event_metadata["invitation_id"]
    db.close()


def test_web_create_plan_email_invitation_records_sent_event(admin_context, monkeypatch):
    client = admin_context["client"]

    def fake_create(db, creator_id, request):
        plan = BettingPlan(
            id=str(uuid.uuid4()), creator_id=creator_id, status=PlanStatus.PENDING,
            bet_amount=request.bet_amount, start_date=request.start_date, end_date=request.end_date,
            description=request.description, creator_initial_weight=request.initial_weight,
            creator_target_weight=request.target_weight,
            creator_target_weight_loss=request.initial_weight - request.target_weight,
        )
        db.add(plan)
        db.flush()
        db.add(Invitation(
            id=str(uuid.uuid4()), plan_id=plan.id, inviter_id=creator_id,
            invitee_email=str(request.invitee_email), invitee_id=None,
            invite_token="web-email-invite-token", expires_at=datetime.utcnow() + timedelta(days=7),
            status=InvitationStatus.PENDING,
        ))
        db.flush()
        return plan

    monkeypatch.setattr(BettingPlanService, "create_plan", staticmethod(fake_create))
    response = client.post(
        "/api/betting-plans",
        headers=admin_context["member"],
        json={
            "bet_amount": 20, "start_date": "2026-12-03T00:00:00", "end_date": "2026-12-20T00:00:00",
            "initial_weight": 80, "target_weight": 75, "invitee_email": "new-person@example.com",
        },
    )

    assert response.status_code == 201
    db = Session()
    event = db.query(GrowthEvent).filter(
        GrowthEvent.event_name == "invite_sent",
        GrowthEvent.user_id == "member-user",
    ).order_by(GrowthEvent.created_at.desc()).first()
    assert event is not None
    assert event.event_metadata["invitation_id"]
    db.close()


def test_confirm_plan_records_plan_activation_event(admin_context, monkeypatch):
    monkeypatch.setattr(
        BettingPlanService,
        "confirm_plan",
        staticmethod(lambda db, plan_id, user_id: {"id": plan_id, "status": "active"}),
    )
    db = Session()
    from app.api.betting_plans import confirm_plan as confirm_plan_route
    result = confirm_plan_route("activated-plan", "member-user", db)
    assert result == {"id": "activated-plan", "status": "active"}
    event = db.query(GrowthEvent).filter(
        GrowthEvent.event_name == "plan_activated",
        GrowthEvent.user_id == "member-user",
        GrowthEvent.idempotency_key == "plan_activated:activated-plan",
    ).one()
    assert event.event_metadata == {"plan_id": "activated-plan"}
    db.close()


def test_doublecheck_confirm_records_plan_activation_event(admin_context, monkeypatch):
    monkeypatch.setattr(
        BettingPlanService,
        "confirm_plan",
        staticmethod(lambda db, plan_id, user_id: {"id": plan_id, "status": "active"}),
    )
    db = Session()
    from app.api.betting_plans import doublecheck_plan, DoubleCheckRequest
    result = doublecheck_plan(
        "doublecheck-activated-plan",
        DoubleCheckRequest(action="confirm"),
        "member-user",
        db,
    )
    assert result == {"id": "doublecheck-activated-plan", "status": "active"}
    event = db.query(GrowthEvent).filter(
        GrowthEvent.event_name == "plan_activated",
        GrowthEvent.user_id == "member-user",
        GrowthEvent.idempotency_key == "plan_activated:doublecheck-activated-plan",
    ).one()
    assert event.event_metadata == {"plan_id": "doublecheck-activated-plan"}
    db.close()


def test_confirm_plan_records_activation_for_invited_member(admin_context, monkeypatch):
    monkeypatch.setattr(
        BettingPlanService,
        "confirm_plan",
        staticmethod(lambda db, plan_id, user_id: {"id": plan_id, "status": "active"}),
    )
    db = Session()
    db.add(BettingPlan(
        id="member-activated-plan", creator_id="admin-user", participant_id="member-user",
        status=PlanStatus.WAITING_DOUBLE_CHECK, bet_amount=20,
        start_date=datetime.utcnow(), end_date=datetime.utcnow() + timedelta(days=30),
        creator_initial_weight=80, creator_target_weight=75, creator_target_weight_loss=5,
        participant_initial_weight=85, participant_target_weight=80, participant_target_weight_loss=5,
    ))
    db.commit()
    from app.api.betting_plans import confirm_plan as confirm_plan_route
    confirm_plan_route("member-activated-plan", "admin-user", db)
    event = db.query(GrowthEvent).filter(
        GrowthEvent.event_name == "plan_activated",
        GrowthEvent.user_id == "member-user",
        GrowthEvent.idempotency_key == "plan_activated:member-activated-plan:member-user",
    ).one()
    assert event.event_metadata == {"plan_id": "member-activated-plan"}
    db.close()


def test_register_started_accepts_active_result_share_referral(admin_context):
    client = admin_context["client"]
    db = Session()
    db.add(AchievementShare(
        id=str(uuid.uuid4()), plan_id="register-start-plan", user_id="member-user",
        share_token="active-register-token",
    ))
    db.commit()
    db.close()
    response = client.post(
        "/api/growth/public-events",
        json={
            "event_name": "register_started",
            "referral_code": "active-register-token",
            "anonymous_id": "mobile-visitor-1",
            "source": "android_register",
        },
    )
    assert response.status_code == 200
    db = Session()
    event = db.query(GrowthEvent).filter(
        GrowthEvent.event_name == "register_started",
        GrowthEvent.anonymous_id == "mobile-visitor-1",
    ).one()
    assert event.referral_code == "active-register-token"
    db.close()


def test_public_landing_and_register_events_are_idempotent_per_visitor(admin_context):
    client = admin_context["client"]
    db = Session()
    db.add(AchievementShare(
        id=str(uuid.uuid4()), plan_id="dedupe-plan", user_id="member-user",
        share_token="dedupe-token",
    ))
    db.commit()
    db.close()

    payload = {
        "event_name": "landing_viewed",
        "referral_code": "dedupe-token",
        "anonymous_id": "same-visitor",
        "source": "web_landing",
    }
    first = client.post("/api/growth/public-events", json=payload)
    second = client.post("/api/growth/public-events", json=payload)
    assert first.status_code == second.status_code == 200
    assert second.json()["already_recorded"] is True

    db = Session()
    assert db.query(GrowthEvent).filter(
        GrowthEvent.event_name == "landing_viewed",
        GrowthEvent.referral_code == "dedupe-token",
        GrowthEvent.anonymous_id == "same-visitor",
    ).count() == 1
    db.close()

    cta_payload = {**payload, "event_name": "cta_clicked"}
    assert client.post("/api/growth/public-events", json=cta_payload).status_code == 200
    duplicate_cta = client.post("/api/growth/public-events", json=cta_payload)
    assert duplicate_cta.json()["already_recorded"] is True


def test_growth_funnel_counts_referred_seven_day_return(admin_context):
    db = Session()
    db.add(BettingPlan(
        id="retention-plan", creator_id="member-user", status=PlanStatus.ACTIVE,
        bet_amount=20, start_date=datetime.utcnow() - timedelta(days=20),
        end_date=datetime.utcnow() + timedelta(days=10), creator_initial_weight=80,
        creator_target_weight=75, creator_target_weight_loss=5,
    ))
    first_at = datetime.utcnow() - timedelta(days=10)
    second_at = datetime.utcnow() - timedelta(days=2)
    db.add(GrowthEvent(
        id=str(uuid.uuid4()), user_id="member-user", event_name="first_check_in",
        referral_code="retention-token", created_at=first_at,
        event_metadata={"plan_id": "retention-plan"},
    ))
    db.add_all([
        CheckIn(
            id=str(uuid.uuid4()), user_id="member-user", plan_id="retention-plan",
            weight=79, check_in_date=(first_at - timedelta(days=1)).date(),
            created_at=first_at,
        ),
        CheckIn(
            id=str(uuid.uuid4()), user_id="member-user", plan_id="retention-plan",
            weight=78, check_in_date=(second_at - timedelta(days=1)).date(),
            created_at=second_at,
        ),
    ])
    db.commit()
    db.close()

    funnel = admin_context["client"].get(
        "/api/admin/growth/funnel?days=30", headers=admin_context["admin"]
    )
    assert funnel.status_code == 200
    assert funnel.json()["retention"] == {
        "eligible_7d_users": 1,
        "returned_7d_users": 1,
        "rate": 100.0,
    }
    assert funnel.json()["share_funnel"]["unit"] == "unique_referral_code"
    assert funnel.json()["user_funnel"]["unit"] == "unique_user_id"
    assert funnel.json()["user_funnel"]["conversion_basis"] == "register_completed"
    assert funnel.json()["cohort_funnel"]["cohort"] == "register_completed_with_referral"
    assert funnel.json()["cross_funnel"]["registered_users_per_share"] == 0.0


def test_growth_funnel_can_be_broken_down_by_source_and_campaign(admin_context):
    db = Session()
    db.add_all([
        GrowthEvent(
            id="source-share", event_name="achievement_shared", source="ios_share",
            campaign="achievement_result", referral_code="source-token",
            event_metadata={}, created_at=datetime.utcnow(),
        ),
        GrowthEvent(
            id="source-register", event_name="register_completed", source="ios_share",
            campaign="achievement_result", referral_code="source-token", user_id="member-user",
            event_metadata={}, created_at=datetime.utcnow(),
        ),
    ])
    db.commit()
    response = admin_context["client"].get(
        "/api/admin/growth/funnel/by-source?days=30",
        headers=admin_context["admin"],
    )
    assert response.status_code == 200
    row = next(item for item in response.json()["rows"] if item["source"] == "ios_share")
    assert row["campaign"] == "achievement_result"
    assert row["stages"]["achievement_shared"] == 1
    assert row["stages"]["register_completed"] == 1


def test_growth_funnel_can_be_broken_down_by_result_share(admin_context):
    db = Session()
    now = datetime.utcnow()
    db.add_all([
        GrowthEvent(
            id="share-detail-created", event_name="achievement_shared", source="ios_share",
            campaign="achievement_result", referral_code="detail-token",
            event_metadata={}, created_at=now,
        ),
        GrowthEvent(
            id="share-detail-landing", event_name="landing_viewed", referral_code="detail-token",
            anonymous_id="visitor-detail", event_metadata={}, created_at=now,
        ),
        GrowthEvent(
            id="share-detail-register", event_name="register_completed", referral_code="detail-token",
            user_id="member-user", event_metadata={}, created_at=now,
        ),
    ])
    db.commit()
    response = admin_context["client"].get(
        "/api/admin/growth/funnel/by-share?days=30",
        headers=admin_context["admin"],
    )
    assert response.status_code == 200
    row = next(item for item in response.json()["rows"] if item["referral_code"] == "detail-token")
    assert row["stages"]["landing_viewed"] == 1
    assert row["stages"]["register_completed"] == 1
    assert row["source"] == "ios_share"
    paged = admin_context["client"].get(
        "/api/admin/growth/funnel/by-share?days=30&limit=1&offset=1",
        headers=admin_context["admin"],
    )
    assert paged.status_code == 200
    assert paged.json()["offset"] == 1


def test_public_invitation_landing_is_private_and_works_with_sqlite_datetime(admin_context):
    db = Session()
    plan_id = str(uuid.uuid4())
    db.add(BettingPlan(
        id=plan_id, creator_id="member-user", status=PlanStatus.PENDING,
        bet_amount=10, start_date=datetime.utcnow(), end_date=datetime.utcnow() + timedelta(days=30),
        creator_initial_weight=80, creator_target_weight=75, creator_target_weight_loss=5,
    ))
    db.add(Invitation(
        id=str(uuid.uuid4()), plan_id=plan_id, inviter_id="member-user",
        invitee_email="new-invitee@example.com", invitee_id=None,
        invite_token="public-invitation-token", expires_at=datetime.utcnow() + timedelta(days=7),
        status=InvitationStatus.PENDING,
    ))
    db.commit()
    db.close()

    response = admin_context["client"].get("/api/invite/public-invitation-token")

    assert response.status_code == 200
    assert "noindex,nofollow,noarchive" in response.text
    assert "private, no-store" in response.headers["cache-control"]
    assert "/register?ref=invite%3Apublic-invitation-token" in response.text
    assert "10" not in response.text


def test_winner_can_create_result_share_and_public_landing_is_sanitized(admin_context):
    plan_id = str(uuid.uuid4())
    db = Session()
    db.add(BettingPlan(
        id=plan_id,
        creator_id="member-user",
        participant_id="admin-user",
        status=PlanStatus.COMPLETED,
        bet_amount=20,
        start_date=datetime.utcnow() - timedelta(days=1),
        end_date=datetime.utcnow() + timedelta(days=29),
        description="我的公开挑战",
        creator_initial_weight=80,
        creator_target_weight=75,
        creator_target_weight_loss=5,
        participant_initial_weight=70,
        participant_target_weight=68,
        participant_target_weight_loss=2,
    ))
    db.add(Settlement(
        id=str(uuid.uuid4()), plan_id=plan_id,
        creator_achieved=True, participant_achieved=False,
        creator_final_weight=74, participant_final_weight=70,
        creator_weight_loss=6, participant_weight_loss=0,
        creator_amount=30, participant_amount=0, platform_fee=0,
    ))
    db.commit()
    db.close()
    client = admin_context["client"]
    response = client.post(
        f"/api/growth/plans/{plan_id}/result-share",
        headers=admin_context["member"],
    )
    assert response.status_code == 200
    share_url = response.json()["share_url"]
    landing = client.get(share_url)
    assert landing.status_code == 200
    assert "减重 6.0 kg" in landing.text
    assert "初始体重" not in landing.text
    assert "最终体重" not in landing.text
    assert "80 kg" not in landing.text
    assert "74.0 kg" not in landing.text
    assert "og:title" in landing.text
    assert "og:image" in landing.text
    assert "为他加油" in landing.text
    assert "分享成果" in landing.text
    assert "我也想完成一个目标" in landing.text
    assert "navigator.share" in landing.text
    assert "web_result_share" in landing.text
    public_result = client.get(share_url.replace("/landing", ""))
    assert public_result.status_code == 200
    assert public_result.headers["cache-control"] == "private, no-store, max-age=0"
    assert public_result.headers["x-robots-tag"] == "noindex, nofollow, noarchive"
    preview = client.get(share_url.replace("/landing", "/og-image.svg"))
    assert preview.status_code == 200
    assert preview.headers["content-type"].startswith("image/svg+xml")
    assert "减重 6.0 kg" in preview.text
    support = client.post(
        share_url.replace("/landing", "/support"),
        json={"anonymous_id": "viewer-1", "reaction": "clap"},
    )
    assert support.status_code == 200
    assert support.json()["supported"] is True
    assert support.json()["reaction"] == "clap"
    assert support.json()["support_count"] == 1
    funnel = client.get("/api/admin/growth/funnel?days=30", headers=admin_context["admin"])
    assert funnel.status_code == 200
    assert funnel.json()["stages"]["support_clicked"] == 1
    assert funnel.json()["retention"] == {
        "eligible_7d_users": 0,
        "returned_7d_users": 0,
        "rate": 0.0,
    }
    cta = client.get(share_url.replace("/landing", "/cta"), follow_redirects=False)
    assert cta.status_code == 307
    assert "ref=" in cta.headers["location"]
    cta_with_campaign = client.get(
        share_url.replace("/landing", "/cta") + "?utm_source=wechat&utm_campaign=winter",
        follow_redirects=False,
    )
    assert "utm_source=wechat" in cta_with_campaign.headers["location"]
    assert "utm_campaign=winter" in cta_with_campaign.headers["location"]
    revoked = client.post(
        share_url.replace("/api/growth/result-shares/", "/api/growth/result-shares/").replace("/landing", "/revoke"),
        headers=admin_context["member"],
    )
    assert revoked.status_code == 200
    assert client.get(share_url).status_code == 404
    re_shared = client.post(
        f"/api/growth/plans/{plan_id}/result-share",
        headers=admin_context["member"],
    )
    assert re_shared.status_code == 200
    assert re_shared.json()["share_token"] != response.json()["share_token"]
    assert client.get(re_shared.json()["share_url"]).status_code == 200
    plan_revoke = client.post(
        f"/api/growth/plans/{plan_id}/result-share/revoke",
        headers=admin_context["member"],
    )
    assert plan_revoke.status_code == 200
    assert plan_revoke.json()["revoked"] is True
    assert client.get(re_shared.json()["share_url"]).status_code == 404


def test_result_share_click_and_support_are_idempotent_for_anonymous_visitor(admin_context):
    client = admin_context["client"]
    plan_id = str(uuid.uuid4())
    db = Session()
    db.add(BettingPlan(
        id=plan_id, creator_id="member-user", participant_id="admin-user", status=PlanStatus.COMPLETED,
        bet_amount=20, start_date=datetime.utcnow() - timedelta(days=30), end_date=datetime.utcnow(),
        creator_initial_weight=80, creator_target_weight=75, creator_target_weight_loss=5,
        participant_initial_weight=70, participant_target_weight=68, participant_target_weight_loss=2,
    ))
    db.add(Settlement(
        id=str(uuid.uuid4()), plan_id=plan_id, creator_achieved=True, participant_achieved=False,
        creator_final_weight=74, participant_final_weight=70, creator_weight_loss=6,
        participant_weight_loss=0, creator_amount=30, participant_amount=0, platform_fee=0,
    ))
    db.commit()
    db.close()
    share = client.post(f"/api/growth/plans/{plan_id}/result-share", headers=admin_context["member"]).json()
    token = share["share_token"]
    click_url = f"/api/growth/result-shares/{token}/share-clicked"
    support_url = f"/api/growth/result-shares/{token}/support"
    assert client.post(support_url, json={"reaction": "clap"}).status_code == 422
    assert client.post(click_url, json={"source": "android"}).status_code == 422
    assert client.post(click_url, json={"anonymous_id": "visitor-1", "source": "wechat"}).json()["recorded"]
    assert client.post(click_url, json={"anonymous_id": "visitor-1", "source": "wechat"}).json()["already_recorded"]
    assert client.post(support_url, json={"anonymous_id": "visitor-1"}).json()["supported"]
    assert client.post(support_url, json={"anonymous_id": "visitor-1"}).json()["already_recorded"]


def test_registration_keeps_result_share_attribution_for_funnel(admin_context):
    client = admin_context["client"]
    db = Session()
    db.add(AchievementShare(
        id=str(uuid.uuid4()), plan_id="attribution-plan", user_id="member-user",
        share_token="share-token-1",
    ))
    db.commit()
    db.close()
    response = client.post("/api/auth/register", json={
        "email": "attributed@example.com",
        "password": "secret123",
        "nickname": "归因用户",
        "gender": "other",
        "age": 29,
        "height": 170,
        "current_weight": 70,
        "referral_code": "share-token-1",
        "growth_source": "wechat",
        "growth_campaign": "winter",
    })
    assert response.status_code == 201
    db = Session()
    event = db.query(GrowthEvent).filter(
        GrowthEvent.event_name == "register_completed",
        GrowthEvent.user_id == response.json()["user_id"],
    ).one()
    assert event.referral_code == "share-token-1"
    assert event.source == "wechat"
    assert event.campaign == "winter"
    db.close()
    organic = client.post("/api/auth/register", json={
        "email": "organic@example.com",
        "password": "secret123",
        "nickname": "自然用户",
        "gender": "other",
        "age": 29,
        "height": 170,
        "current_weight": 70,
    })
    assert organic.status_code == 201
    funnel = client.get("/api/admin/growth/funnel?days=30", headers=admin_context["admin"])
    assert funnel.status_code == 200
    assert funnel.json()["stages"]["register_completed"] == 1
