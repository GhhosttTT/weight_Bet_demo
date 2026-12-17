from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from app.models import Balance, BettingPlan, Transaction
from app.services.payment_service import PaymentService
from app.utils.plan_time import plan_has_ended
from tests.test_check_in_photo_security import Session, headers, photo_context  # noqa: F401


PLAN_URL = "/api/betting-plans"
START = datetime(2026, 12, 19, 16, tzinfo=timezone.utc)
END = datetime(2026, 12, 20, 16, tzinfo=timezone.utc)


@pytest.fixture
def no_payment(monkeypatch):
    calls = []
    monkeypatch.setattr(PaymentService, "freeze_funds", staticmethod(
        lambda *_, **__: calls.append("synthetic") or SimpleNamespace(success=True)
    ))
    return calls


def submit(api, start, end):
    return api.post(PLAN_URL, headers=headers("photo-owner"), json={
        "bet_amount": 1, "start_date": start, "end_date": end,
        "initial_weight": 80, "target_weight": 75,
    })


@pytest.mark.parametrize(("start", "end"), [
    ("2026-12-19T16:00:00Z", "2026-12-20T16:00:00Z"),
    ("2026-12-20T00:00:00+08:00", "2026-12-21T00:00:00+08:00"),
    ("2026-12-19T11:00:00-05:00", "2026-12-20T11:00:00-05:00"),
    ("2026-12-19T16:00:00", "2026-12-20T16:00:00"),
    ("2026-12-20T00:00:00+08:00", "2026-12-20T16:00:00"),
    ("2026-12-19T16:00:00", "2026-12-20T11:00:00-05:00"),
])
def test_create_keeps_equivalent_instants_even_if_storage_lacks_tzinfo(photo_context, no_payment, start, end):
    response = submit(photo_context, start, end)
    assert response.status_code == 201
    with Session() as db:
        saved = db.get(BettingPlan, response.json()["id"])
        assert saved.start_date == START.replace(tzinfo=None)
        assert saved.end_date == END.replace(tzinfo=None)
        assert not plan_has_ended(saved.end_date, END - timedelta(microseconds=1))
        assert plan_has_ended(saved.end_date, END)
        assert db.query(Transaction).count() == db.query(Balance).count() == 0
    assert len(no_payment) == 1


@pytest.mark.parametrize(("start", "end"), [
    ("2026-12-19", "2026-12-20"),
    ("2026-12-19T16:00:00", "2026-12-20T00:00:00+08:00"),
    ("2026-12-20T00:00:00+08:00", "2026-12-19T16:00:00Z"),
    ("2026-12-20T00:00:00+08:00", "2026-12-19T15:59:59Z"),
    ("2026-01-01T00:00:00Z", "2027-01-02T00:00:00Z"),
])
def test_bad_order_and_unsupported_date_only_formats_remain_rejected(photo_context, no_payment, start, end):
    c = TestClient(photo_context.app, raise_server_exceptions=False)
    try:
        response = submit(c, start, end)
    finally:
        c.close()
    assert response.status_code == 422
    assert no_payment == []
