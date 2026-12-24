"""
邀请 API 路由
"""
from typing import Optional
from urllib.parse import quote
from fastapi import APIRouter, Depends, HTTPException, status, Query, Response
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session, contains_eager, joinedload
from app.models.balance import Balance
from pydantic import BaseModel, EmailStr
from app.database import get_db
from app.middleware.auth import get_current_user, get_current_user_id
from app.services.invitation_service import InvitationService
from app.services.invitation_email_service import InvitationEmailService
from app.models.invitation import Invitation, InvitationStatus
from app.models.user import User
from app.models.growth_event import add_growth_event_once
from app.config import settings
from datetime import datetime, timezone
import uuid

router = APIRouter()


def _invitation_expired(expires_at: Optional[datetime]) -> bool:
    """统一处理 SQLite 返回 naive datetime、PostgreSQL 返回 aware datetime 的差异。"""
    if expires_at is None:
        return True
    if expires_at.tzinfo is not None:
        return expires_at <= datetime.now(timezone.utc)
    return expires_at <= datetime.utcnow()


class InviteFriendRequest(BaseModel):
    """邀请好友请求"""
    invitee_email: EmailStr


class InvitationResponse(BaseModel):
    """邀请响应"""
    invitation_id: str
    plan_id: str
    inviter_id: str
    invitee_email: str
    invitee_id: Optional[str]
    status: str
    sent_at: str
    viewed_at: Optional[str]
    responded_at: Optional[str]
    invite_url: Optional[str] = None
    requires_registration: bool = False
    delivery_status: str = "link_generated"
    delivery_attempted_at: Optional[str] = None


@router.post("/betting-plans/{plan_id}/invite")
def invite_friend_to_plan(
    plan_id: str,
    request: InviteFriendRequest,
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    邀请好友参与减肥计划
    
    - **plan_id**: 计划 ID
    - **invitee_email**: 被邀请者邮箱
    
    返回创建的邀请对象
    """
    invitation = InvitationService.create_invitation(
        db=db,
        plan_id=plan_id,
        inviter_id=current_user_id,
        invitee_email=request.invitee_email
    )
    inviter = db.query(User).filter(User.id == current_user_id).first()
    add_growth_event_once(
        db,
        idempotency_key=f"invite_sent:{invitation.id}",
        id=str(uuid.uuid4()),
        user_id=current_user_id,
        event_name="invite_sent",
        referral_code=getattr(inviter, "growth_referral_code", None),
        source=getattr(inviter, "growth_source", None),
        campaign=getattr(inviter, "growth_campaign", None),
        event_metadata={"plan_id": plan_id, "invitation_id": invitation.id},
    )
    db.commit()
    
    return {
        "invitation_id": invitation.id,
        "plan_id": invitation.plan_id,
        "inviter_id": invitation.inviter_id,
        "invitee_email": invitation.invitee_email,
        "invitee_id": invitation.invitee_id,
        "status": invitation.status.value,
        "sent_at": invitation.sent_at.isoformat() if invitation.sent_at else None,
        "viewed_at": invitation.viewed_at.isoformat() if invitation.viewed_at else None,
        "responded_at": invitation.responded_at.isoformat() if invitation.responded_at else None,
        "invite_url": f"{settings.PUBLIC_APP_URL.rstrip('/')}/api/invite/{invitation.invite_token}",
        "requires_registration": invitation.invitee_id is None,
        "delivery_status": invitation.delivery_status,
        "delivery_attempted_at": invitation.delivery_attempted_at.isoformat() if invitation.delivery_attempted_at else None,
    }


@router.get("/invite/{invite_token}", response_class=HTMLResponse, include_in_schema=False)
def public_invitation(invite_token: str, db: Session = Depends(get_db)):
    invitation = InvitationService.joinable(db).filter(Invitation.invite_token == invite_token).first()
    if invitation:
        heading = "有人邀请你一起完成一个目标"
        description = "使用收到邀请的邮箱登录或注册，先看计划时间和需要冻结的金额，再决定是否加入。"
        register_url = "/register?ref=invite%3A" + quote(invite_token, safe="")
        action = f"<a href='{register_url}'>登录或注册，查看邀请</a>"
    else:
        heading = "暂时无法打开这份邀请"
        description = "邀请可能已处理、已过期或计划已结束。请先查看自己的计划，仍需参加时请联系好友重新邀请。"
        action = ""
    return HTMLResponse(
        status_code=200 if invitation else 404,
        content=f"""<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>
        <meta name='viewport' content='width=device-width,initial-scale=1'>
        <meta name='robots' content='noindex,nofollow,noarchive'>
        <title>加入 Weight Bet 邀请</title>
        <style>
        body{{margin:0;background:#f7f4ef;color:#24302b;font-family:system-ui,sans-serif}}
        main{{max-width:520px;margin:12vh auto;padding:28px}}
        section{{background:#fff;border-radius:24px;padding:32px;box-shadow:0 18px 50px #24302b18}}
        p{{line-height:1.7;color:#59655f}}small{{color:#994c2f}}
        a{{display:block;text-align:center;padding:14px;border-radius:14px;background:#24302b;
           color:#fff;text-decoration:none;font-weight:700}}
        </style></head><body><main><section><small>WEIGHT BET / INVITATION</small>
        <h1>{heading}</h1><p>{description}</p>{action}</section></main></body></html>""",
        headers={"Cache-Control": "private, no-store, max-age=0", "X-Robots-Tag": "noindex, nofollow, noarchive"},
    )


@router.post("/invitations/{invitation_id}/resend")
def resend_invitation(
    invitation_id: str,
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """重试未注册邀请的邮件投递；链接本身保持不变。"""
    invitation = db.query(Invitation).filter(Invitation.id == invitation_id).first()
    if not invitation:
        raise HTTPException(status_code=404, detail="邀请不存在")
    if invitation.inviter_id != current_user_id:
        raise HTTPException(status_code=403, detail="只有邀请者可以重发邀请")
    if invitation.invitee_id is not None:
        raise HTTPException(status_code=409, detail="已注册用户请通过应用内通知查看邀请")
    if invitation.status != InvitationStatus.PENDING or _invitation_expired(invitation.expires_at):
        raise HTTPException(status_code=409, detail="邀请已处理或已过期")
    plan = invitation.plan
    inviter = db.query(User).filter(User.id == current_user_id).first()
    delivery_status, delivery_error = InvitationEmailService.deliver(invitation, plan, inviter)
    invitation.delivery_status = delivery_status
    invitation.delivery_attempted_at = datetime.utcnow()
    invitation.delivery_error = delivery_error
    db.commit()
    return {
        "invitation_id": invitation.id,
        "delivery_status": invitation.delivery_status,
        "delivery_attempted_at": invitation.delivery_attempted_at.isoformat(),
        "invite_url": f"{settings.PUBLIC_APP_URL.rstrip('/')}/api/invite/{invitation.invite_token}",
    }


@router.post("/invite/{invite_token}/claim")
def claim_invitation(
    invite_token: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    invitation = InvitationService.claim(db, user, invite_token)
    db.commit()
    return {"invitation_id": invitation.id, "plan_id": invitation.plan_id, "status": invitation.status.value}


@router.get("/invitations/join-options")
def join_options(
    response: Response,
    invitation_id: Optional[str] = Query(None, alias="id", min_length=1, max_length=36),
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Return only the recipient's actionable choices, without contact or weight data."""
    response.headers["Cache-Control"] = "private, no-store"
    query = InvitationService.joinable(db).filter(Invitation.invitee_id == current_user_id)
    if invitation_id is not None:
        query = query.filter(Invitation.id == invitation_id)
    options = query.options(
        contains_eager(Invitation.plan), joinedload(Invitation.inviter)
    ).order_by(Invitation.sent_at.desc(), Invitation.id).all()
    if invitation_id is not None and not options:
        raise HTTPException(404, "这份邀请已失效或不属于当前账号，请核对邮箱或联系好友")
    balance = db.get(Balance, current_user_id)
    return {
        "available_balance": balance.available_balance if balance else None,
        "demo": settings.PAYMENT_PROVIDER == "demo",
        "invitations": [
            {
                "invitation_id": item.id,
                "plan_id": item.plan_id,
                "inviter_name": item.inviter.nickname,
                "bet_amount": item.plan.bet_amount,
                "start_date": item.plan.start_date,
                "end_date": item.plan.end_date,
                "expires_at": item.expires_at,
            }
            for item in options
        ],
    }


@router.get("/invitations")
def get_user_invitations(
    status: Optional[str] = Query(None, description="邀请状态筛选"),
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    获取当前用户的邀请列表
    
    - **status**: 可选的状态筛选（pending, viewed, accepted, rejected, expired）
    
    返回邀请列表
    """
    # 验证状态参数
    invitation_status = None
    if status:
        try:
            invitation_status = InvitationStatus(status)
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail=f"无效的状态值: {status}"
            )
    
    invitations = InvitationService.get_user_invitations(
        db=db,
        user_id=current_user_id,
        status=invitation_status
    )
    
    return {
        "invitations": [
            {
                "invitation_id": inv.id,
                "plan_id": inv.plan_id,
                "inviter_id": inv.inviter_id,
                "inviter_name": inv.inviter.nickname if inv.inviter else None,
                "invitee_email": inv.invitee_email,
                "status": inv.status.value,
                "sent_at": inv.sent_at.isoformat() if inv.sent_at else None,
                "viewed_at": inv.viewed_at.isoformat() if inv.viewed_at else None,
                "responded_at": inv.responded_at.isoformat() if inv.responded_at else None,
                "delivery_status": inv.delivery_status,
                "delivery_attempted_at": inv.delivery_attempted_at.isoformat() if inv.delivery_attempted_at else None,
                # 计划信息
                "bet_amount": inv.plan.bet_amount if inv.plan else None,
                "target_weight_loss": inv.plan.creator_target_weight_loss if inv.plan else None,
                "duration_days": (inv.plan.end_date - inv.plan.start_date).days if inv.plan else None,
                "start_date": inv.plan.start_date.isoformat() if inv.plan and inv.plan.start_date else None,
                "end_date": inv.plan.end_date.isoformat() if inv.plan and inv.plan.end_date else None
            }
            for inv in invitations
        ],
        "total": len(invitations)
    }


@router.get("/invitations/{invitation_id}")
def get_invitation_details(
    invitation_id: str,
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    获取邀请详情
    
    - **invitation_id**: 邀请 ID
    
    返回邀请详情和完整计划信息
    """
    from app.models.invitation import Invitation
    
    invitation = db.query(Invitation).filter(Invitation.id == invitation_id).first()
    
    if not invitation:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="邀请不存在"
        )
    
    # 验证权限：只有邀请者或被邀请者可以查看
    if invitation.inviter_id != current_user_id and invitation.invitee_id != current_user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="无权限查看此邀请"
        )
    
    plan = invitation.plan
    
    return {
        "invitation_id": invitation.id,
        "status": invitation.status.value,
        "sent_at": invitation.sent_at.isoformat() if invitation.sent_at else None,
        "viewed_at": invitation.viewed_at.isoformat() if invitation.viewed_at else None,
        "responded_at": invitation.responded_at.isoformat() if invitation.responded_at else None,
        "delivery_status": invitation.delivery_status,
        "delivery_attempted_at": invitation.delivery_attempted_at.isoformat() if invitation.delivery_attempted_at else None,
        # 完整计划信息
        "plan": {
            "plan_id": plan.id,
            "creator_id": plan.creator_id,
            "creator_name": plan.creator.nickname if plan.creator else None,
            "bet_amount": plan.bet_amount,
            "start_date": plan.start_date.isoformat() if plan.start_date else None,
            "end_date": plan.end_date.isoformat() if plan.end_date else None,
            "creator_initial_weight": plan.creator_initial_weight,
            "creator_target_weight": plan.creator_target_weight,
            "creator_target_weight_loss": plan.creator_target_weight_loss,
            "description": plan.description,
            "status": plan.status.value
        }
    }


@router.post("/invitations/{invitation_id}/view")
def mark_invitation_viewed(
    invitation_id: str,
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    标记邀请为已查看
    
    - **invitation_id**: 邀请 ID
    
    更新 viewed_at 时间戳和状态
    """
    from datetime import datetime
    from app.models.invitation import Invitation
    
    invitation = db.query(Invitation).filter(Invitation.id == invitation_id).first()
    
    if not invitation:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="邀请不存在"
        )
    
    # 验证权限：只有被邀请者可以标记为已查看
    if invitation.invitee_id != current_user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="只有被邀请者可以标记为已查看"
        )
    
    # 更新状态
    updated_invitation = InvitationService.update_invitation_status(
        db=db,
        invitation_id=invitation_id,
        new_status=InvitationStatus.VIEWED,
        response_time=datetime.now(timezone.utc)
    )
    
    return {
        "invitation_id": updated_invitation.id,
        "status": updated_invitation.status.value,
        "viewed_at": updated_invitation.viewed_at.isoformat() if updated_invitation.viewed_at else None,
        "message": "邀请已标记为已查看"
    }


@router.post("/invitations/{invitation_id}/mark-seen")
def mark_invitation_seen(
    invitation_id: str,
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    标记邀请已展示（兼容客户端命名）
    - 限制：只有被邀请者可以标记
    """
    # 直接调用现有的标记为已查看逻辑
    return mark_invitation_viewed(invitation_id, current_user_id, db)
