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

from app.models.invitation import Invitation, InvitationStatus
from app.models.betting_plan import BettingPlan, PlanStatus
from app.models.user import User
from app.services.friend_search_service import FriendSearchService
from app.services.notification_service import NotificationService
from app.services.invitation_email_service import InvitationEmailService
from app.logger import get_logger

logger = get_logger()


class InvitationService:
    """邀请服务类"""

    @staticmethod
    def joinable(db: Session):
        """Shared by public links, account binding and the private join page."""
        now = datetime.now(timezone.utc)
        return db.query(Invitation).join(Invitation.plan).filter(
            Invitation.status.in_((InvitationStatus.PENDING, InvitationStatus.VIEWED)),
            Invitation.expires_at > now,
            BettingPlan.status == PlanStatus.PENDING,
            BettingPlan.participant_id.is_(None),
            BettingPlan.end_date > now,
        )

    @staticmethod
    def claim(db: Session, user: User, token: str) -> Invitation:
        invitation = InvitationService.joinable(db).filter(
            Invitation.invite_token == token
        ).with_for_update(of=Invitation).first()
        if not invitation:
            raise HTTPException(404, "邀请已失效或计划已结束，请联系好友重新邀请")
        if invitation.invitee_id and invitation.invitee_id != user.id:
            raise HTTPException(409, "邀请已绑定其他账号，请使用收到邀请的邮箱登录")
        if invitation.invitee_email.lower() != user.email.lower():
            raise HTTPException(403, "请使用邀请邮箱注册或登录")
        invitation.invitee_id = user.id
        return invitation
    
    @staticmethod
    def create_invitation(
        db: Session,
        plan_id: str,
        inviter_id: str,
        invitee_email: str,
        *, defer_delivery: bool = False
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
        plan = db.query(BettingPlan).filter(BettingPlan.id == plan_id).first()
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
        invitee = db.query(User).filter(User.email == invitee_email).first()
        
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
            invite_token=secrets.token_hex(32),
            expires_at=datetime.now(timezone.utc) + timedelta(days=7),
            status=InvitationStatus.PENDING,
            sent_at=datetime.utcnow()
        )
        
        db.add(invitation)
        try:
            if defer_delivery:
                db.flush()
            else:
                db.commit()
        except IntegrityError as exc:
            # 并发请求可能同时通过前置查询，唯一约束仍是最终防线。
            if not defer_delivery:
                db.rollback()
            logger.warning("Concurrent duplicate invitation for plan {}: {}", plan_id, str(exc))
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="该计划已有邀请"
            )
        if not defer_delivery:
            db.refresh(invitation)
        
        logger.info(
            "Invitation created: id={}, plan_id={}, inviter_id={}, invitee_id={}",
            invitation.id, plan_id, inviter_id, invitee.id if invitee else None
        )
        
        if defer_delivery:
            return invitation
        return InvitationService.deliver_invitation(db, invitation)

    @staticmethod
    def deliver_invitation(db: Session, invitation: Invitation) -> Invitation:
        """Deliver an already committed invitation using the existing delivery contract."""
        plan = invitation.plan
        invitee = invitation.invitee
        plan_id = invitation.plan_id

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
        status: Optional[InvitationStatus] = None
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
        query = db.query(Invitation).filter(
            Invitation.invitee_id == user_id
        )
        
        if status:
            query = query.filter(Invitation.status == status)
        
        invitations = query.order_by(Invitation.sent_at.desc()).all()
        
        return invitations
    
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
        ).populate_existing().with_for_update().first()
        
        if not invitation:
            logger.warning("Invitation not found: {}", invitation_id)
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="邀请不存在"
            )
        
        # A delayed read receipt must never reopen an accepted or declined invitation.
        if new_status == InvitationStatus.VIEWED:
            if invitation.status == InvitationStatus.VIEWED:
                return invitation
            if invitation.status != InvitationStatus.PENDING:
                raise HTTPException(409, "邀请已处理，请刷新邀请列表")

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
