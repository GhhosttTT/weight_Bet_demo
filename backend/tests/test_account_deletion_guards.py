import pytest

from app.models import Balance, BettingPlan, PlanStatus, Transaction, User
from app.models.transaction import TransactionStatus, TransactionType
from tests.test_check_in_photo_security import Session, headers, photo_context  # noqa: F401


@pytest.mark.parametrize(("available", "frozen", "word"), [
    (50, 0, "余额"), (-5, 0, "余额"), (0, 5, "冻结"), (0, -5, "余额"),
])
def test_nonzero_balance_blocks_account_deletion(photo_context, available, frozen, word):
    with Session.begin() as db:
        db.get(BettingPlan, "photo-plan").status = PlanStatus.COMPLETED
        # Simulate a historical inconsistent row; current DB checks reject
        # negative balances during ordinary application writes.
        legacy_negative = available < 0 or frozen < 0
        if legacy_negative:
            db.connection().exec_driver_sql("PRAGMA ignore_check_constraints = ON")
        try:
            db.add(Balance(user_id="photo-owner", available_balance=available, frozen_balance=frozen))
            db.flush()
        finally:
            if legacy_negative:
                db.connection().exec_driver_sql("PRAGMA ignore_check_constraints = OFF")
    response = photo_context.delete("/api/users/photo-owner", headers=headers("photo-owner"))
    with Session() as db:
        balance = db.get(Balance, "photo-owner")
        assert (response.status_code, balance.available_balance, balance.frozen_balance) == (400, available, frozen)
    assert word in response.json()["message"]


@pytest.mark.parametrize("kind", [TransactionType.CHARGE, TransactionType.WITHDRAW])
def test_pending_provider_operation_blocks_account_deletion(photo_context, kind):
    with Session.begin() as db:
        db.get(BettingPlan, "photo-plan").status = PlanStatus.COMPLETED
        db.add(Transaction(
            id="qa-unfinished", user_id="photo-owner", type=kind,
            status=TransactionStatus.PENDING, amount=5,
        ))
    response = photo_context.delete("/api/users/photo-owner", headers=headers("photo-owner"))
    assert response.status_code == 400
    assert "交易" in response.json()["message"]
    with Session() as db:
        transaction = db.get(Transaction, "qa-unfinished")
        assert transaction.status == TransactionStatus.PENDING
        assert transaction.amount == 5
        assert db.get(Balance, "photo-owner") is None
        assert db.get(User, "photo-owner").email == "owner@example.com"


@pytest.mark.parametrize("status", [PlanStatus.PENDING, PlanStatus.WAITING_DOUBLE_CHECK, PlanStatus.ACTIVE])
def test_unfinished_plan_blocks_either_participant_deletion(photo_context, status):
    with Session.begin() as db:
        db.get(BettingPlan, "photo-plan").status = status
    for user in ("photo-owner", "photo-participant"):
        response = photo_context.delete(f"/api/users/{user}", headers=headers(user))
        assert response.status_code == 400
        assert "计划" in response.json()["message"]


def test_resolved_account_history_does_not_block_zero_balance_deletion(photo_context):
    with Session.begin() as db:
        db.get(BettingPlan, "photo-plan").status = PlanStatus.COMPLETED
        db.add(Balance(user_id="photo-owner", available_balance=0, frozen_balance=0))
        db.add(Transaction(
            id="qa-resolved", user_id="photo-owner", type=TransactionType.CHARGE,
            status=TransactionStatus.COMPLETED, amount=5,
        ))
    response = photo_context.delete("/api/users/photo-owner", headers=headers("photo-owner"))
    assert response.status_code == 200
    with Session() as db:
        assert db.get(Transaction, "qa-resolved").status == TransactionStatus.COMPLETED
        balance = db.get(Balance, "photo-owner")
        assert (balance.available_balance, balance.frozen_balance) == (0, 0)
