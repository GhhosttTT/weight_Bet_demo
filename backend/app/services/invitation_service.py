"""
邀请服务
"""
import uuid
import secrets
from typing import Optional, List
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from fastapi import HTTPException, status

from app.models.invitation import Invitation, InvitationStatus, invitation_expired
from app.models.betting_plan import BettingPlan, PlanStatus
from app.models.user import DELETED_PASSWORD_HASH, User
from app.services.friend_search_service import FriendSearchService
from app.services.notification_service import NotificationService
from app.services.invitation_email_service import InvitationEmailService
from app.logger import get_logger

logger = get_logger()


ACTIONABLE_INVITATION_STATUSES = (InvitationStatus.PENDING, InvitationStatus.VIEWED)
CANCELLABLE_INVITATION_STATUSES = (*ACTIONABLE_INVITATION_STATUSES, InvitationStatus.ACCEPTED)


class InvitationService:
    """邀请服务类"""
    
    @staticmethod
    def expire_for_cancelled_plan(db: Session, plan_id: str) -> None:
        """Expire the matching invitation in the caller's cancellation transaction."""
        db.query(Invitation).filter(
            Invitation.plan_id == plan_id,
            Invitation.status.in_(CANCELLABLE_INVITATION_STATUSES),
        ).update({Invitation.status: InvitationStatus.EXPIRED}, synchronize_session=False)

    @staticmethod
    def effective_status(invitation: Invitation, *, now: Optional[datetime] = None) -> InvitationStatus:
        # Preserve historical decisions. Only unfinished invitations lose their
        # actionability at expiry or when the plan leaves the invitation window.
        if invitation.status in ACTIONABLE_INVITATION_STATUSES and (
            not invitation.plan
            or invitation.plan.status != PlanStatus.PENDING
            or invitation_expired(invitation.expires_at, now=now)
        ):
            return InvitationStatus.EXPIRED
        if (invitation.status == InvitationStatus.ACCEPTED and invitation.plan
                and invitation.plan.status == PlanStatus.CANCELLED):
            return InvitationStatus.EXPIRED
        return invitation.status

    @staticmethod
    def has_deleted_party(invitation: Invitation) -> bool:
        return any(user is not None and user.password_hash == DELETED_PASSWORD_HASH
                   for user in (invitation.inviter, invitation.invitee))

    @staticmethod
    def lock_pending_plan(db: Session, invitation: Invitation) -> BettingPlan:
        # Cancellation locks the plan first. Refresh the invite after taking the same
        # lock so an older view/claim cannot write back over a newer cancellation.
        plan = db.query(BettingPlan).filter(
            BettingPlan.id == invitation.plan_id
        ).populate_existing().with_for_update().first()
        if not plan or plan.status != PlanStatus.PENDING:
            raise HTTPException(status_code=409, detail="计划已关闭，无法处理此邀请")
        db.refresh(invitation)
        if InvitationService.has_deleted_party(invitation):
            raise HTTPException(status_code=409, detail="邀请关联的账户已注销")
        return plan

    @staticmethod
    def lock_live_invitation_accounts(db: Session, *account_ids: Optional[str]) -> dict[str, User]:
        """Caller locks plan first; account deletion never takes a plan row lock."""
        accounts = {}
        for account_id in sorted({account_id for account_id in account_ids if account_id is not None}):
            account = db.query(User).filter(User.id == account_id).populate_existing().with_for_update().first()
            if account is None or account.password_hash == DELETED_PASSWORD_HASH:
                raise HTTPException(status_code=409, detail="邀请关联的账户已注销")
            accounts[account_id] = account
        return accounts

    @staticmethod
    def lock_invitation_claim(db: Session, invitation: Invitation, claimant_id: Optional[str]) -> None:
        InvitationService.lock_pending_plan(db, invitation)
        InvitationService.lock_live_invitation_accounts(
            db, invitation.inviter_id, invitation.invitee_id, claimant_id
        )
        # An account deletion can expire the row without a plan lock.
        db.refresh(invitation)

    @staticmethod
    def create_invitation(
        db: Session,
        plan_id: str,
        inviter_id: str,
        invitee_email: str
    ) -> Invitation:
        """
        创建邀请记录
        
        Args:
            db: 数据库会话
            plan_id: 计划 ID
            inviter_id: 邀请者 ID
            invitee_email: 被邀请者邮箱
            
        Returns:
            Invitation: 创建的邀请对象
            
        Raises:
            HTTPException: 各种验证失败的情况
        """
        # 步骤 1: 验证计划
        plan = db.query(BettingPlan).filter(BettingPlan.id == plan_id).with_for_update().first()
        if not plan:
            logger.warning("Plan not found: {}", plan_id)
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="计划不存在"
            )
        
        # 验证邀请者是计划创建者
        if plan.creator_id != inviter_id:
            logger.warning(
                "User {} is not the creator of plan {}",
                inviter_id, plan_id
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="只有创建者可以邀请好友"
            )
        
        # 验证计划状态
        if plan.status != PlanStatus.PENDING:
            logger.warning(
                "Plan {} is not in PENDING status: {}",
                plan_id, plan.status
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="计划状态不允许邀请"
            )
        
        # 步骤 2: 验证邮箱格式
        if not FriendSearchService.validate_email_format(invitee_email):
            logger.warning("Invalid email format: {}", invitee_email)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="邮箱格式无效"
            )
        
        # 步骤 3: 检查计划是否已经有邀请
        # invitations.plan_id 是唯一键，一个计划只允许保留一条邀请记录。
        # 这里提前返回业务错误，避免第二条邀请在提交时变成数据库 500。
        existing_invitation = db.query(Invitation).filter(
            Invitation.plan_id == plan_id
        ).first()
        if existing_invitation:
            logger.warning("Invitation already exists for plan {} and email {}", plan_id, invitee_email)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "该用户已被邀请"
                    if existing_invitation.invitee_email.lower() == invitee_email.lower()
                    else "该计划已有其他邀请"
                )
            )
        
        # 步骤 4: 搜索被邀请用户
        target_id = db.query(User.id).filter(User.email == invitee_email).scalar()
        accounts = InvitationService.lock_live_invitation_accounts(db, inviter_id, target_id)
        invitee = accounts.get(target_id)
        if invitee and invitee.email != invitee_email:
            raise HTTPException(status_code=409, detail="邀请对象已更新，请重新查找后再试")
        
        # 验证不能邀请自己
        if invitee and invitee.id == inviter_id:
            logger.warning("User {} tried to invite themselves", inviter_id)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="不能邀请自己"
            )
        
        # 步骤 5: 创建邀请记录
        invitation = Invitation(
            id=str(uuid.uuid4()),
            plan_id=plan_id,
            inviter_id=inviter_id,
            invitee_email=invitee_email,
            invitee_id=invitee.id if invitee else None,
            invite_token=secrets.token_urlsafe(32),
            expires_at=datetime.now(timezone.utc) + timedelta(days=7),
            status=InvitationStatus.PENDING,
            sent_at=datetime.utcnow()
        )
        
        db.add(invitation)
        try:
            db.commit()
        except IntegrityError as exc:
            # 并发请求可能同时通过前置查询，唯一约束仍是最终防线。
            db.rollback()
            logger.warning("Concurrent duplicate invitation for plan {}: {}", plan_id, str(exc))
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="该计划已有邀请"
            )
        db.refresh(invitation)
        
        logger.info(
            "Invitation created: id={}, plan_id={}, inviter_id={}, invitee_id={}",
            invitation.id, plan_id, inviter_id, invitee.id if invitee else None
        )
        
        # 步骤 6: 发送通知或邮件，并持久化真实投递状态。
        try:
            if not invitee:
                delivery_status, delivery_error = InvitationEmailService.deliver(
                    invitation, plan, plan.creator
                )
                invitation.delivery_status = delivery_status
                invitation.delivery_attempted_at = datetime.utcnow()
                invitation.delivery_error = delivery_error
                db.commit()
                db.refresh(invitation)
                return invitation
            # 计算计划时长（天数）
            duration_days = (plan.end_date - plan.start_date).days
            
            # 构建通知数据
            notification_data = {
                "invitation_id": invitation.id,
                "plan_id": plan_id,
                "inviter_name": plan.creator.nickname,
                "bet_amount": plan.bet_amount,
                "target_weight_loss": plan.creator_target_weight_loss,
                "duration_days": duration_days
            }
            
            # 发送邀请通知
            notification_result = NotificationService.send_plan_invitation_notification(
                db=db,
                user_id=invitee.id,
                plan_id=plan_id,
                creator_name=plan.creator.nickname
            )
            
            logger.info(
                "Invitation notification sent to user {}",
                invitee.id
            )
            invitation.delivery_status = "in_app" if notification_result.success else "pending_delivery"
            invitation.delivery_attempted_at = datetime.utcnow()
            invitation.delivery_error = None if notification_result.success else notification_result.message[:500]
            db.commit()
            db.refresh(invitation)
        except Exception as e:
            # 通知发送失败不应影响邀请创建
            logger.error(
                "Failed to send invitation notification: {}",
                str(e)
            )
            invitation.delivery_status = "failed"
            invitation.delivery_attempted_at = datetime.utcnow()
            invitation.delivery_error = str(e)[:500]
            db.commit()
            db.refresh(invitation)
        
        return invitation
    
    @staticmethod
    def get_invitation_by_plan(
        db: Session,
        plan_id: str
    ) -> Optional[Invitation]:
        """
        根据计划 ID 获取邀请
        
        Args:
            db: 数据库会话
            plan_id: 计划 ID
            
        Returns:
            Optional[Invitation]: 邀请对象，如果不存在则返回 None
        """
        invitation = db.query(Invitation).filter(
            Invitation.plan_id == plan_id
        ).first()
        
        return invitation
    
    @staticmethod
    def get_user_invitations(
        db: Session,
        user_id: str,
        status: Optional[InvitationStatus] = None,
        *,
        now: Optional[datetime] = None
    ) -> List[Invitation]:
        """
        获取用户的邀请列表
        
        Args:
            db: 数据库会话
            user_id: 用户 ID
            status: 可选的状态筛选
            
        Returns:
            List[Invitation]: 邀请列表
        """
        query = db.query(Invitation).join(Invitation.plan).filter(
            Invitation.invitee_id == user_id
        )
        if status == InvitationStatus.EXPIRED:
            query = query.filter(Invitation.status.in_((
                InvitationStatus.EXPIRED, *CANCELLABLE_INVITATION_STATUSES,
            )))
        elif status is not None:
            query = query.filter(Invitation.status == status)

        invitations = query.order_by(Invitation.sent_at.desc()).all()
        if status is None:
            return invitations

        as_of = now if now is not None else datetime.now(timezone.utc)
        return [inv for inv in invitations if InvitationService.effective_status(inv, now=as_of) == status]

    @staticmethod
    def update_invitation_status(
        db: Session,
        invitation_id: str,
        new_status: InvitationStatus,
        response_time: datetime
    ) -> Invitation:
        """
        更新邀请状态
        
        Args:
            db: 数据库会话
            invitation_id: 邀请 ID
            new_status: 新状态
            response_time: 响应时间
            
        Returns:
            Invitation: 更新后的邀请对象
            
        Raises:
            HTTPException: 邀请不存在
        """
        invitation = db.query(Invitation).filter(
            Invitation.id == invitation_id
        ).first()
        
        if not invitation:
            logger.warning("Invitation not found: {}", invitation_id)
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="邀请不存在"
            )
        
        # 更新状态
        invitation.status = new_status
        
        # 根据状态更新相应的时间戳
        if new_status == InvitationStatus.VIEWED:
            invitation.viewed_at = response_time
        elif new_status in [InvitationStatus.ACCEPTED, InvitationStatus.REJECTED]:
            invitation.responded_at = response_time
        
        db.commit()
        db.refresh(invitation)
        
        logger.info(
            "Invitation status updated: id={}, status={}",
            invitation_id, new_status
        )
        
        return invitation
