from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from sqlalchemy import event, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.api import betting_plans
from app.models import Balance, BettingPlan, Gender, Transaction, User
from app.models.growth_event import GrowthEvent
from app.services.notification_service import NotificationService
from app.utils.security import create_access_token
from tests.test_create_plan_atomic_ledger import USER, local_api  # noqa: F401


def submit(client, *, invitee=None, amount=1):
    now = datetime.now(timezone.utc)
    payload = {
        "bet_amount": amount, "start_date": now.isoformat(),
        "end_date": (now + timedelta(days=5)).isoformat(),
        "initial_weight": 80, "target_weight": 75,
    }
    if invitee:
        payload["invitee_id"] = invitee
    return client.post(
        "/api/betting-plans",
        headers={"Authorization": "Bearer " + create_access_token({"sub": USER})},
        json=payload,
    )


def assert_one_completed_core_write(engine, response):
    assert response.status_code == 201
    with Session(engine) as db:
        plan = db.query(BettingPlan).one()
        ledger = db.query(Transaction).one()
        assert response.json()["id"] == plan.id == ledger.related_plan_id
        balance = db.get(Balance, USER)
        assert (balance.available_balance, balance.frozen_balance) == (9, 1)
        assert db.query(GrowthEvent).count() == 0


def test_creation_returns_real_receipt_when_growth_insert_fails(local_api):
    client, engine, _ = local_api
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TRIGGER reject_first_plan_event BEFORE INSERT ON growth_events
            WHEN NEW.event_name = 'first_plan_created'
            BEGIN SELECT RAISE(ABORT, 'synthetic growth-only database fault'); END
        """))
    assert_one_completed_core_write(engine, submit(client))
    # Core rejection still propagates even when growth is unavailable.
    assert submit(client, amount=20).status_code == 402


def test_post_creation_attribution_read_failure_keeps_success(local_api, monkeypatch):
    client, engine, _ = local_api
    real_create = betting_plans.BettingPlanService.create_plan

    def create_then_fail_growth_read(db, *args):
        plan = real_create(db, *args)

        def analytics_query_fault(_state):
            raise OperationalError(None, None, RuntimeError("synthetic growth-only read failure"))

        event.listen(db, "do_orm_execute", analytics_query_fault, once=True)
        return plan

    monkeypatch.setattr(betting_plans.BettingPlanService, "create_plan", staticmethod(create_then_fail_growth_read))
    assert_one_completed_core_write(engine, submit(client))


def test_late_growth_commit_failure_does_not_invalidate_core_receipt(local_api, monkeypatch):
    client, engine, _ = local_api
    real_add = betting_plans.add_growth_event_once

    def add_then_fail_commit(db, **kwargs):
        result = real_add(db, **kwargs)

        def analytics_commit_fault(_session):
            raise OperationalError(None, None, RuntimeError("synthetic growth-only commit failure"))

        event.listen(db, "before_commit", analytics_commit_fault, once=True)
        return result

    monkeypatch.setattr(betting_plans, "add_growth_event_once", add_then_fail_commit)
    assert_one_completed_core_write(engine, submit(client))


def test_successful_first_creation_and_invite_preserve_attribution_and_dedup(local_api, monkeypatch):
    client, engine, _ = local_api
    with Session(engine) as db, db.begin():
        creator = db.get(User, USER)
        creator.growth_referral_code = "synthetic-referral"
        creator.growth_source = "qa"
        creator.growth_campaign = "qa-test"
        db.add(User(id="synthetic-invitee", email="invitee@example.com", password_hash="unused",
                    nickname="Synthetic invitee", gender=Gender.OTHER, age=30, height=170,
                    current_weight=75))
    monkeypatch.setattr(NotificationService, "send_plan_invitation_notification", staticmethod(
        lambda **_: SimpleNamespace(success=True)
    ))
    first = submit(client)
    second = submit(client, invitee="synthetic-invitee")
    assert first.status_code == second.status_code == 201
    with Session(engine) as db:
        events = {row.event_name: row for row in db.query(GrowthEvent).all()}
        assert set(events) == {"first_plan_created", "invite_sent"}
        assert len(db.query(GrowthEvent).all()) == 2
        assert events["first_plan_created"].idempotency_key == f"first_plan_created:{USER}"
        assert events["first_plan_created"].event_metadata["plan_id"] == first.json()["id"]
        invite = events["invite_sent"]
        assert invite.idempotency_key == "invite_sent:" + invite.event_metadata["invitation_id"]
        assert invite.event_metadata["plan_id"] == second.json()["id"]
        assert all((row.referral_code, row.source, row.campaign) == ("synthetic-referral", "qa", "qa-test")
                   for row in events.values())
