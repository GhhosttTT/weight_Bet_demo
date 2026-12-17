from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
import pytest

from app.models import Balance, BettingPlan, PlanStatus, Settlement, Transaction
from app.utils.plan_time import plan_has_ended
from tests.test_check_in_photo_security import Session, headers, photo_context  # noqa: F401


URL = "/api/settlements/calculate/photo-plan"


def set_plan(amount, *, expired=True, state=PlanStatus.ACTIVE):
    with Session.begin() as db:
        plan = db.get(BettingPlan, "photo-plan")
        plan.bet_amount = amount
        plan.end_date = datetime.utcnow() + timedelta(hours=-1 if expired else 1)
        plan.status = state


def assert_no_ledger_changes():
    with Session() as db:
        assert db.query(Transaction).count() == 0
        assert db.query(Settlement).count() == 0
        assert db.query(Balance).count() == 0


@pytest.mark.parametrize("amount", [0.01, 20.50])
def test_members_get_same_read_only_preview(photo_context, amount):
    set_plan(amount)
    left = photo_context.get(URL, headers=headers("photo-owner"))
    right = photo_context.get(URL, headers=headers("photo-participant"))
    assert left.status_code == right.status_code == 200
    assert left.json() == right.json()
    preview = left.json()
    values = [Decimal(str(preview[k])) for k in ("creator_amount", "participant_amount", "platform_fee")]
    assert sum(values) == Decimal(str(preview["total_bet"])) == Decimal(str(amount)) * 2
    assert photo_context.get(URL, headers=headers("photo-outsider")).status_code == 403
    assert_no_ledger_changes()


@pytest.mark.parametrize("amount", [0, -1, 0.004])
def test_invalid_legacy_amount_has_clear_error_without_calculation(photo_context, amount):
    set_plan(amount)
    # Turn app exceptions into their actual HTTP status, including baseline 500.
    c = TestClient(photo_context.app, raise_server_exceptions=False)
    try:
        for member in ("photo-owner", "photo-participant"):
            response = c.get(URL, headers=headers(member))
            assert response.status_code == 409
            assert response.json()["message"] == "该计划的金额记录异常，暂时无法预览结算，请联系支持。"
    finally:
        c.close()
    assert_no_ledger_changes()


@pytest.mark.parametrize(("expired", "state", "status_code"), [
    (False, PlanStatus.ACTIVE, 409), (True, PlanStatus.COMPLETED, 400),
])
def test_existing_preview_lifecycle_checks_remain_in_place(photo_context, expired, state, status_code):
    set_plan(20.50, expired=expired, state=state)
    assert photo_context.get(URL, headers=headers("photo-owner")).status_code == status_code
    assert_no_ledger_changes()


def test_exact_utc_cutoff_is_inclusive_for_naive_storage_and_equivalent_offsets(photo_context, monkeypatch):
    instant = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)

    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)

    monkeypatch.setattr("app.services.settlement_service.datetime", FixedClock)
    for offset, expected in ((timedelta(microseconds=1), 409), (timedelta(), 200)):
        with Session.begin() as db:
            plan = db.get(BettingPlan, "photo-plan")
            plan.bet_amount = 20.50
            plan.end_date = (instant + offset).replace(tzinfo=None)
        response = photo_context.get(URL, headers=headers("photo-owner"))
        assert response.status_code == expected
    for offset in (timezone(timedelta(hours=8)), timezone(timedelta(hours=-5))):
        assert plan_has_ended(instant.astimezone(offset), instant)
        assert not plan_has_ended((instant + timedelta(microseconds=1)).astimezone(offset), instant)
    assert_no_ledger_changes()
