"""Private, read-only view of pre-activation decisions and the caller's own stake."""
from datetime import datetime, timezone

from sqlalchemy import and_, case, func, or_
from sqlalchemy.orm import Session, aliased

from app.models.betting_plan import BettingPlan, PlanStatus
from app.models.invitation import Invitation
from app.models.transaction import Transaction, TransactionStatus, TransactionType
from app.models.user import User


def plan_progress(db: Session, user_id: str, plan_id: str | None, offset: int):
    # One statement so a concurrent decision cannot mix old plan and new ledger states.
    movements = db.query(
        Transaction.related_plan_id.label("plan"),
        func.sum(case((Transaction.type == TransactionType.FREEZE, Transaction.amount))).label("held"),
        func.sum(case((Transaction.type == TransactionType.UNFREEZE, Transaction.amount))).label("released"),
    ).filter(
        Transaction.user_id == user_id,
        Transaction.status == TransactionStatus.COMPLETED,
        Transaction.type.in_([TransactionType.FREEZE, TransactionType.UNFREEZE]),
    ).group_by(Transaction.related_plan_id).subquery()
    p = BettingPlan
    creator, participant = aliased(User), aliased(User)
    query = db.query(
        p, creator.nickname, participant.nickname, Invitation.responded_at,
        movements.c.held, movements.c.released,
    ).join(creator, creator.id == p.creator_id).outerjoin(
        participant, participant.id == p.participant_id
    ).outerjoin(Invitation, Invitation.plan_id == p.id).outerjoin(
        movements, movements.c.plan == p.id
    )
    # Cancellation clears participant_id. A former member can still see their receipt.
    member = or_(p.creator_id == user_id, p.participant_id == user_id, movements.c.held.isnot(None))
    if plan_id:
        query = query.filter(p.id == plan_id, or_(member, and_(
            Invitation.invitee_id == user_id, p.status == PlanStatus.PENDING,
            p.participant_id.is_(None),
        )))
    else:
        query = query.filter(member).order_by(
            (p.status == PlanStatus.WAITING_DOUBLE_CHECK).desc(), p.created_at.desc(), p.id
        ).offset(offset).limit(21)

    rows = query.all()
    now = datetime.now(timezone.utc)
    items = []
    for plan, owner, peer, responded, held, released in rows[:20]:
        state = plan.status
        is_creator = plan.creator_id == user_id
        waiting = state == PlanStatus.WAITING_DOUBLE_CHECK
        end = plan.end_date
        ended = (end if end.tzinfo else end.replace(tzinfo=timezone.utc)) <= now
        actions = []
        if waiting and is_creator:
            if not ended and plan.participant_id:
                actions.append("confirm")
            actions.append("cancel")
        elif waiting and plan.participant_id == user_id:
            actions.append("reject")
        elif state == PlanStatus.PENDING and is_creator and not plan.participant_id:
            actions.append("revoke")

        if state == PlanStatus.COMPLETED or (state == PlanStatus.CANCELLED and plan.activated_at):
            funds = "see_settlement"
        elif held is None and state == PlanStatus.PENDING and not is_creator and released is None:
            funds = "not_joined"
        elif held != plan.bet_amount:
            funds = "verify"
        elif released == held and state in (PlanStatus.CANCELLED, PlanStatus.REJECTED, PlanStatus.EXPIRED):
            funds = "released"
        elif released is None and state in (PlanStatus.PENDING, PlanStatus.WAITING_DOUBLE_CHECK, PlanStatus.ACTIVE):
            funds = "frozen"
        else:
            funds = "verify"

        items.append({
            "id": plan.id, "status": state.value, "role": "creator" if is_creator else "participant",
            "peer": peer if is_creator else owner, "amount": plan.bet_amount, "funds": funds,
            "created_at": plan.created_at, "end_date": end, "ended": ended,
            "waiting_since": responded if waiting else None,
            "goal_kg": plan.participant_target_weight_loss if waiting and is_creator else None,
            "actions": actions,
        })
    return {"plans": items, "more": len(rows) > 20}
