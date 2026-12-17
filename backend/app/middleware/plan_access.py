"""Shared visibility boundary for private plan details and comments."""
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.betting_plan import BettingPlan
from app.models.invitation import Invitation, InvitationStatus


def require_plan_visibility(db: Session, plan_id: str, user_id: str) -> None:
    plan = db.query(BettingPlan).filter(BettingPlan.id == plan_id).first()
    if not plan:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="计划不存在")
    if user_id in (plan.creator_id, plan.participant_id):
        return

    invitation = db.query(Invitation.id).filter(
        Invitation.plan_id == plan_id,
        Invitation.invitee_id == user_id,
        Invitation.status.in_([InvitationStatus.PENDING, InvitationStatus.VIEWED]),
    ).first()
    if invitation is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权查看该计划详情")
