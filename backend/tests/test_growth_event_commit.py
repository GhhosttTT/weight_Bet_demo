"""邀请接受后的增长事件必须在已有激活记录场景下持久化。"""

import uuid
from datetime import datetime, timedelta
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import BettingPlan, Gender, GrowthEvent, Invitation, InvitationStatus, User
from app.schemas.betting_plan import AcceptPlanRequest
from app.api.betting_plans import accept_plan


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_invite_accepted_is_committed_for_existing_joined_user(db_session):
    user = User(
        id="invitee-commit-user",
        email="invitee-commit@example.com",
        password_hash="hash",
        nickname="Invitee",
        gender=Gender.OTHER,
        age=30,
        height=170,
        current_weight=70,
    )
    creator = User(
        id="inviter-commit-user",
        email="inviter-commit@example.com",
        password_hash="hash",
        nickname="Inviter",
        gender=Gender.OTHER,
        age=30,
        height=170,
        current_weight=70,
    )
    plan = BettingPlan(
        id="invite-commit-plan",
        creator_id=creator.id,
        status="pending",
        bet_amount=10,
        start_date=datetime.utcnow(),
        end_date=datetime.utcnow() + timedelta(days=30),
        creator_initial_weight=80,
        creator_target_weight=75,
        creator_target_weight_loss=5,
    )
    invitation = Invitation(
        id="invite-commit-record",
        plan_id=plan.id,
        inviter_id=creator.id,
        invitee_email=user.email,
        invitee_id=user.id,
        invite_token="invite-commit-token",
        expires_at=datetime.utcnow() + timedelta(days=7),
        status=InvitationStatus.PENDING,
    )
    db_session.add_all([user, creator, plan, invitation])
    db_session.add(GrowthEvent(
        id=str(uuid.uuid4()),
        user_id=user.id,
        event_name="first_plan_joined",
        event_metadata={},
    ))
    db_session.commit()

    with patch("app.api.betting_plans.BettingPlanService.accept_plan", return_value=plan):
        accept_plan(
            plan_id=plan.id,
            request=AcceptPlanRequest(initial_weight=70, target_weight=65),
            current_user_id=user.id,
            db=db_session,
        )

    assert db_session.query(GrowthEvent).filter_by(
        user_id=user.id,
        event_name="invite_accepted",
        idempotency_key="invite_accepted:invite-commit-record",
    ).one()
