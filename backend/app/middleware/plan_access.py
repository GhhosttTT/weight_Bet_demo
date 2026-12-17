"""Shared visibility boundary for private plan details and comments."""
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.models.betting_plan import BettingPlan, PlanStatus
from app.models.invitation import Invitation, InvitationStatus, invitation_expired


VISIBLE_INVITATION_STATES = (InvitationStatus.PENDING, InvitationStatus.VIEWED)


def visible_plan_filter(user_id: str):
    """List/count the same members and live invitations as detail authorization."""
    return or_(
        BettingPlan.creator_id == user_id,
        BettingPlan.participant_id == user_id,
        and_(
            BettingPlan.status == PlanStatus.PENDING,
            BettingPlan.invitation.has(and_(
                Invitation.invitee_id == user_id,
                Invitation.status.in_(VISIBLE_INVITATION_STATES),
                Invitation.expires_at > datetime.now(timezone.utc),
            )),
        ),
    )


def require_plan_visibility(db: Session, plan_id: str, user_id: str) -> None:
    plan = db.query(BettingPlan).filter(BettingPlan.id == plan_id).first()
    if not plan:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="计划不存在")
    if user_id in (plan.creator_id, plan.participant_id):
        return

    if plan.status == PlanStatus.PENDING:
        invitation = db.query(Invitation.expires_at).filter(
            Invitation.plan_id == plan_id,
            Invitation.invitee_id == user_id,
            Invitation.status.in_(VISIBLE_INVITATION_STATES),
        ).first()
        if invitation is not None and not invitation_expired(invitation.expires_at):
            return

    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权查看该计划详情")
