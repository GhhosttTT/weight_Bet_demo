"""Regression coverage for the same timestamp settlement uses to open."""
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import BettingPlan, CheckIn, Gender, PlanStatus, ReviewStatus, User
from app.services import check_in_service, plan_status_manager
from app.services.payment_service import PaymentService
from app.utils.plan_time import plan_has_ended
from app.utils.security import create_access_token


# After local midnight in China and the +14 zone, but before midnight in UTC.
CUT = datetime(2026, 1, 16, 16, 30, tzinfo=timezone.utc)


class Clock(datetime):
    instant = CUT

    @classmethod
    def now(cls, tz=None):
        return cls.instant.astimezone(tz) if tz else cls.instant.replace(tzinfo=None)

    @classmethod
    def utcnow(cls):
        return cls.instant.astimezone(timezone.utc).replace(tzinfo=None)


@pytest.fixture
def sandbox(monkeypatch):
    Clock.instant = CUT
    monkeypatch.setattr(check_in_service, "datetime", Clock)
    monkeypatch.setattr(plan_status_manager, "datetime", Clock)
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)
    ids = {name: str(uuid4()) for name in ("author", "peer", "admin")}
    with session() as db:
        for name, user_id in ids.items():
            db.add(User(
                id=user_id, email=f"{name}@example.com", password_hash="qa-only",
                nickname=name, gender=Gender.OTHER, age=30, height=170, current_weight=72,
                role="admin" if name == "admin" else "user",
            ))
        db.commit()

    def override_db():
        with session() as db:
            yield db

    original = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app, base_url="http://127.0.0.1") as client:
            def api(actor, method, path, **kwargs):
                auth = create_access_token({"sub": ids[actor]})
                return client.request(method, path, headers={"Authorization": f"Bearer {auth}"}, **kwargs)
            yield session, ids, api
    finally:
        if original:
            app.dependency_overrides[get_db] = original
        else:
            app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def add_plan(db, ids, end, state=PlanStatus.ACTIVE):
    plan = BettingPlan(
        id=str(uuid4()), creator_id=ids["author"], participant_id=ids["peer"],
        status=state, bet_amount=10,
        start_date=(CUT - timedelta(days=4)).replace(tzinfo=None), end_date=end,
        creator_initial_weight=72, creator_target_weight=68, creator_target_weight_loss=4,
        participant_initial_weight=80, participant_target_weight=76, participant_target_weight_loss=4,
    )
    db.add(plan)
    return plan


def test_cutoff_is_equal_for_offset_aware_and_naive_database_datetimes():
    china = timezone(timedelta(hours=8))
    local_cutoff = CUT.astimezone(china)
    assert not plan_has_ended(local_cutoff, CUT - timedelta(microseconds=1))
    assert plan_has_ended(local_cutoff, CUT)
    assert plan_has_ended(CUT.replace(tzinfo=None), local_cutoff)
    assert plan_has_ended(CUT.replace(tzinfo=None), CUT + timedelta(microseconds=1))


def test_exact_cutoff_blocks_abandon_before_any_finance_action(sandbox, monkeypatch):
    session, ids, api = sandbox
    with session() as db:
        plan_id = add_plan(db, ids, CUT.replace(tzinfo=None)).id
        db.commit()

    def unexpected_funds(*args, **kwargs):
        pytest.fail("closed plan entered funds logic")

    monkeypatch.setattr(PaymentService, "unfreeze_funds", unexpected_funds)
    monkeypatch.setattr(PaymentService, "transfer_funds", unexpected_funds)
    r = api("author", "POST", f"/api/betting-plans/{plan_id}/abandon", json={"confirmation": True})
    assert r.status_code == 409
    assert "计划已到期" in r.json()["message"]
    with session() as db:
        assert db.query(BettingPlan).filter_by(id=plan_id).one().status == PlanStatus.ACTIVE


def test_check_in_backfill_and_east_asian_current_day_are_kept_before_cutoff(sandbox):
    session, ids, api = sandbox
    with session() as db:
        plan_id = add_plan(db, ids, (CUT + timedelta(days=3)).replace(tzinfo=None)).id
        db.commit()

    def entry(day):
        return api("author", "POST", "/api/check-ins", json={
            "plan_id": plan_id, "weight": 71, "check_in_date": day.isoformat(),
        })

    assert entry(date(2026, 1, 15)).status_code == 201
    assert entry(date(2026, 1, 16)).status_code == 201
    assert entry(date(2026, 1, 17)).status_code == 201  # 00:30 on Jan 17 in China.
    future = entry(date(2026, 1, 18))
    assert future.status_code == 422 and "未来日期" in future.json()["message"]


@pytest.mark.parametrize("has_choice", [False, True])
def test_cutoff_keeps_settlement_preview_unchanged_after_first_choice_or_none(sandbox, has_choice):
    session, ids, api = sandbox
    with session() as db:
        plan_id = add_plan(db, ids, CUT.replace(tzinfo=None)).id
        db.commit()
    if has_choice:
        choice = api("author", "POST", f"/api/settlement-choices/{plan_id}", json={
            "self_achieved": False, "opponent_achieved": False,
        })
        assert choice.status_code == 200

    preview = f"/api/settlements/calculate/{plan_id}"
    before = api("author", "GET", preview).json()
    for valid_prior_date in (date(2026, 1, 15), date(2026, 1, 16)):
        r = api("peer", "POST", "/api/check-ins", json={
            "plan_id": plan_id, "weight": 74, "check_in_date": valid_prior_date.isoformat(),
        })
        assert r.status_code == 409 and "计划已到期" in r.json()["message"]
    assert before == api("peer", "GET", preview).json()


def test_final_settlement_hides_pending_review_and_does_not_block_active_review(sandbox):
    session, ids, api = sandbox

    def setup(state):
        with session() as db:
            pid = add_plan(db, ids, (CUT - timedelta(seconds=1)).replace(tzinfo=None), state).id
            cid = str(uuid4())
            db.add(CheckIn(
                id=cid, plan_id=pid, user_id=ids["author"], weight=67,
                check_in_date=date(2026, 1, 15), review_status=ReviewStatus.PENDING,
            ))
            db.commit()
        return pid,cid

    final_plan, final_id = setup(PlanStatus.COMPLETED)
    active_plan, active_id = setup(PlanStatus.ACTIVE)
    choice = api("author", "POST", f"/api/settlement-choices/{active_plan}", json={
        "self_achieved": False, "opponent_achieved": False,
    })
    assert choice.status_code == 200

    queue = api("admin", "GET", "/api/admin/check-ins/pending").json()
    assert {r["id"] for r in queue} == {active_id}
    overview = api("admin", "GET", "/api/admin/dashboard").json()
    assert overview["pending_check_ins"] == 1

    req = {"review_status": "approved"}
    for actor, method, prefix in (("admin", "PATCH", "/api/admin"), ("peer", "POST", "/api")):
        reply = api(actor, method, f"{prefix}/check-ins/{final_id}/review", json=req)
        assert reply.status_code == 409 and "已完成结算" in reply.json()["message"]
    assert api("admin", "PATCH", f"/api/admin/check-ins/{active_id}/review", json=req).status_code == 200
    with session() as db:
        assert db.query(CheckIn).filter_by(id=final_id).one().review_status == ReviewStatus.PENDING
        assert db.query(CheckIn).filter_by(id=active_id).one().review_status == ReviewStatus.APPROVED
