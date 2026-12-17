from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from app.database import Base, get_db
from app.main import app
from app.models import Balance, BettingPlan, Gender, Transaction, User
from app.models.transaction import TransactionStatus, TransactionType
from app.utils.security import create_access_token


USER = "synthetic-create-owner"


@pytest.fixture
def local_api(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'isolated.sqlite'}")

    @event.listens_for(engine, "connect")
    def enable_fk(connection, _):
        connection.execute("PRAGMA foreign_keys = ON")

    Base.metadata.create_all(engine)
    with Session(engine) as db, db.begin():
        db.add(User(
            id=USER, role="user", email="synthetic-create@example.invalid",
            password_hash="unused-test-password", nickname="Synthetic owner",
            gender=Gender.OTHER, age=30, height=170, current_weight=80,
        ))
        db.flush()
        db.add(Balance(user_id=USER, available_balance=10, frozen_balance=0))

    control = {"fail_commit": False, "staged": False}

    class InjectBeforeCommit(Session):
        def commit(self):
            if control["fail_commit"]:
                # All 3 writes are staged but none is visible to a separate session.
                assert self.query(BettingPlan).count() == self.query(Transaction).count() == 1
                assert self.get(Balance, USER).frozen_balance == 1
                with Session(engine) as observer:
                    assert observer.query(BettingPlan).count() == observer.query(Transaction).count() == 0
                    assert observer.get(Balance, USER).frozen_balance == 0
                control["staged"] = True
                raise RuntimeError("synthetic failure before commit")
            return super().commit()

    def use_fixture_db():
        with InjectBeforeCommit(engine) as db:
            yield db

    app.dependency_overrides[get_db] = use_fixture_db
    client = TestClient(app)
    try:
        yield client, engine, control
    finally:
        client.close()
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def create(client, amount):
    now = datetime.now(timezone.utc)
    return client.post(
        "/api/betting-plans",
        headers={"Authorization": "Bearer " + create_access_token({"sub": USER})},
        json={"bet_amount": amount, "start_date": now.isoformat(),
              "end_date": (now + timedelta(days=5)).isoformat(),
              "initial_weight": 80, "target_weight": 75},
    )


def test_create_plan_and_local_ledger_commit_together_with_fk_enforced(local_api):
    client, engine, _ = local_api
    response = create(client, 1)
    assert response.status_code == 201
    with Session(engine) as db:
        assert db.connection().exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
        plan = db.get(BettingPlan, response.json()["id"])
        funding = db.query(Transaction).one()
        assert funding.related_plan_id == plan.id and funding.user_id == USER
        assert funding.amount == 1 and funding.type == TransactionType.FREEZE
        assert funding.status == TransactionStatus.COMPLETED
        balance = db.get(Balance, USER)
        assert (balance.available_balance, balance.frozen_balance) == (9, 1)


@pytest.mark.parametrize(("amount", "fail_commit", "expected"), [(11, False, 402), (1, True, 500)])
def test_failed_create_rolls_back_plan_and_virtual_ledger(local_api, amount, fail_commit, expected):
    client, engine, control = local_api
    control["fail_commit"] = fail_commit
    assert create(client, amount).status_code == expected
    assert control["staged"] is fail_commit
    with Session(engine) as db:
        assert db.query(BettingPlan).count() == db.query(Transaction).count() == 0
        balance = db.get(Balance, USER)
        assert (balance.available_balance, balance.frozen_balance) == (10, 0)
