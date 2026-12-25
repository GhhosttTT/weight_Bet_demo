"""
对赌计划 API 路由
"""
from fastapi import APIRouter, Depends, Query, HTTPException, Response, status
from app.config import settings
from app.services.plan_progress import plan_progress
import uuid
from sqlalchemy.orm import Session
from typing import List, Optional
from app.database import get_db
from app.schemas.betting_plan import CreatePlanRequest, AcceptPlanRequest, PlanResponse, AbandonPlanRequest, AbandonPlanResponse
from app.services.betting_plan_service import BettingPlanService
from app.middleware.auth import get_current_user_id
from app.models.betting_plan import PlanStatus, BettingPlan
from app.models.invitation import Invitation, InvitationStatus
from app.models.user import User
from app.models.growth_event import GrowthEvent, add_growth_event_once
from pydantic import BaseModel

router = APIRouter()


def _record_plan_activation_event(db: Session, plan_id: str, user_id: str, idempotency_key: str = None) -> None:
    """按参与用户记录计划进入 active，兼容所有确认入口。"""
    user = db.query(User).filter(User.id == user_id).first()
    add_growth_event_once(
        db, idempotency_key=idempotency_key or f"plan_activated:{plan_id}",
        id=str(uuid.uuid4()), user_id=user_id,
        event_name="plan_activated",
        referral_code=getattr(user, "growth_referral_code", None),
        source=getattr(user, "growth_source", None),
        campaign=getattr(user, "growth_campaign", None),
        event_metadata={"plan_id": plan_id},
    )


def _record_plan_activation_for_members(db: Session, plan_id: str, actor_id: str) -> None:
    """确认计划时同时归因创建者和参与者，避免邀请用户在激活阶段丢失。"""
    plan = db.query(BettingPlan).filter(BettingPlan.id == plan_id).first()
    member_ids = {actor_id}
    if plan:
        member_ids.update(member_id for member_id in (plan.creator_id, plan.participant_id) if member_id)
    for member_id in member_ids:
        key = f"plan_activated:{plan_id}" if member_id == actor_id else f"plan_activated:{plan_id}:{member_id}"
        _record_plan_activation_event(db, plan_id, member_id, key)


@router.post("", response_model=PlanResponse, status_code=201)
def create_plan(
    request: CreatePlanRequest,
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    创建对赌计划
    
    - **bet_amount**: 赌金金额
    - **start_date**: 开始日期
    - **end_date**: 结束日期
    - **initial_weight**: 初始体重
    - **target_weight**: 目标体重
    - **description**: 计划描述 (可选)
    - **invitee_id**: 已注册邀请对象 ID (可选)
    - **invitee_email**: 邀请对象邮箱；支持未注册用户 (可选)
    """
    # “首个计划”只代表用户主动创建的第一份计划；参与别人的计划不能提前消耗该增长阶段。
    had_plan = db.query(BettingPlan.id).filter(
        BettingPlan.creator_id == current_user_id
    ).first() is not None
    plan = BettingPlanService.create_plan(db, current_user_id, request)
    user = db.query(User).filter(User.id == current_user_id).first()
    if not had_plan:
        add_growth_event_once(
            db, idempotency_key=f"first_plan_created:{current_user_id}",
            id=str(uuid.uuid4()), user_id=current_user_id,
            event_name="first_plan_created",
            # 注册时已验证的成果令牌是唯一归因来源，不能由创建计划请求覆盖。
            referral_code=getattr(user, "growth_referral_code", None),
            source=getattr(user, "growth_source", None),
            campaign=getattr(user, "growth_campaign", None),
            event_metadata={"plan_id": plan.id},
        )
    # 各端可在创建请求中携带 invitee_id 或 invitee_email；统一在 API 层记录发出邀请。
    if request.invitee_id or request.invitee_email:
        invitation = db.query(Invitation).filter(
            Invitation.plan_id == plan.id,
            Invitation.inviter_id == current_user_id,
        ).first()
        if invitation:
            add_growth_event_once(
                db, idempotency_key=f"invite_sent:{invitation.id}",
                id=str(uuid.uuid4()), user_id=current_user_id,
                event_name="invite_sent",
                referral_code=getattr(user, "growth_referral_code", None),
                source=getattr(user, "growth_source", None),
                campaign=getattr(user, "growth_campaign", None),
                event_metadata={"plan_id": plan.id, "invitation_id": invitation.id},
            )
    db.commit()
    return plan


@router.get("/me/progress")
def progress(
    response: Response,
    plan: Optional[str] = Query(None, min_length=1, max_length=36),
    offset: int = Query(0, ge=0),
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    result = plan_progress(db, current_user_id, plan, offset)
    if plan and not result["plans"]:
        raise HTTPException(404, "未找到该账号的计划，请核对登录账号")
    response.headers["Cache-Control"] = "private, no-store"
    return {**result, "demo": settings.PAYMENT_PROVIDER == "demo"}


@router.get("/{plan_id}", response_model=PlanResponse)
def get_plan_details(
    plan_id: str,
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    获取计划详情
    
    - **plan_id**: 计划 ID
    """
    plan = db.query(BettingPlan).filter(BettingPlan.id == plan_id).first()
    if not plan:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="计划不存在"
        )

    is_participant = current_user_id in (plan.creator_id, plan.participant_id)
    has_active_invitation = db.query(Invitation).filter(
        Invitation.plan_id == plan_id,
        Invitation.invitee_id == current_user_id,
        Invitation.status.in_([InvitationStatus.PENDING, InvitationStatus.VIEWED])
    ).first() is not None
    if not is_participant and not has_active_invitation:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="无权查看该计划详情"
        )

    return BettingPlanService.get_plan_details(db, plan_id)


@router.post("/{plan_id}/accept", response_model=PlanResponse)
def accept_plan(
    plan_id: str,
    request: AcceptPlanRequest,
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    接受对赌计划
    
    - **plan_id**: 计划 ID
    - **initial_weight**: 参与者初始体重
    - **target_weight**: 参与者目标体重
    
    参与者接受后，计划状态为 waiting_double_check，等待创建者确认
    """
    plan = BettingPlanService.accept_plan(db, plan_id, current_user_id, request)
    user = db.query(User).filter(User.id == current_user_id).first()
    invitation = db.query(Invitation).filter(
        Invitation.plan_id == plan_id,
        Invitation.invitee_id == current_user_id,
    ).first()
    if invitation:
        add_growth_event_once(
            db, idempotency_key=f"invite_accepted:{invitation.id}",
            id=str(uuid.uuid4()), user_id=current_user_id,
            event_name="invite_accepted",
            referral_code=getattr(user, "growth_referral_code", None),
            source=getattr(user, "growth_source", None),
            campaign=getattr(user, "growth_campaign", None),
            event_metadata={"plan_id": plan_id, "invitation_id": invitation.id},
        )
    # “首个计划参与”与“首个计划创建”分开记录，避免把通过好友进入并接受计划的用户漏算为激活。
    already_joined = db.query(GrowthEvent.id).filter(
        GrowthEvent.user_id == current_user_id,
        GrowthEvent.event_name == "first_plan_joined",
    ).first() is not None
    if not already_joined:
        add_growth_event_once(
            db, idempotency_key=f"first_plan_joined:{current_user_id}",
            id=str(uuid.uuid4()), user_id=current_user_id,
            event_name="first_plan_joined",
            referral_code=getattr(user, "growth_referral_code", None),
            source=getattr(user, "growth_source", None),
            campaign=getattr(user, "growth_campaign", None),
            event_metadata={"plan_id": plan_id},
        )
    # 无论用户是否已有 first_plan_joined，都必须提交本次 invite_accepted。
    # 否则老用户接受新邀请时，增长事件会随请求结束回滚。
    db.commit()
    return plan


@router.post("/{plan_id}/confirm", response_model=PlanResponse)
def confirm_plan(
    plan_id: str,
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    确认对赌计划生效（创建者确认参与者的计划）
    
    - **plan_id**: 计划 ID
    
    只有创建者可以确认，确认后计划正式生效（active）
    """
    plan = BettingPlanService.confirm_plan(db, plan_id, current_user_id)
    _record_plan_activation_for_members(db, plan_id, current_user_id)
    db.commit()
    return plan


@router.post("/{plan_id}/reject")
def reject_plan(
    plan_id: str,
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
    expected_status: Optional[PlanStatus] = None,
):
    """
    拒绝对赌计划
    
    - **plan_id**: 计划 ID
    """
    return BettingPlanService.reject_plan(db, plan_id, current_user_id, expected_status=expected_status)


@router.post("/{plan_id}/cancel")
def cancel_plan(
    plan_id: str,
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
    expected_status: Optional[PlanStatus] = None,
):
    """
    取消对赌计划
    
    - **plan_id**: 计划 ID
    
    注意：只有创建者可以取消未生效的计划
    """
    return BettingPlanService.cancel_plan(db, plan_id, current_user_id, expected_status=expected_status)


@router.post("/{plan_id}/revoke")
def revoke_plan(
    plan_id: str,
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    撤销对赌计划（创建者撤销待接受的计划）
    
    - **plan_id**: 计划 ID
    
    只有创建者可以撤销待接受的计划，双方冻结金额原路返还
    """
    return BettingPlanService.revoke_plan(db, plan_id, current_user_id)


@router.post("/{plan_id}/abandon")
def abandon_plan(
    plan_id: str,
    request: AbandonPlanRequest,
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    放弃对赌计划
    
    - **plan_id**: 计划 ID
    - **confirmation**: 必须明确确认
    - **expected_status**: 用户确认时的状态，放弃已生效计划必须传 active
    
    根据计划状态处理不同的放弃逻辑：
    - pending 或 waiting_double_check 状态：解冻各自的赌金
    - active 状态：明确确认放弃后对方获得双方赌金
    """
    if not request.confirmation:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="必须确认放弃计划后才能继续"
        )

    from app.services.plan_status_manager import InvalidStateTransitionError, PlanStatusManager
    from app.schemas.payment import AbandonResult
    
    try:
        result: AbandonResult = PlanStatusManager.abandon_plan(
            db, plan_id, current_user_id, expected_status=request.expected_status
        )
    except InvalidStateTransitionError as exc:
        if request.expected_status is None:
            raise HTTPException(409, "请刷新进度。如要放弃进行中的计划，请升级客户端后重新确认。") from exc
        raise HTTPException(409, "计划状态已变化，请刷新进度") from exc
    except ValueError as exc:
        raise HTTPException(403, "无权放弃该计划或计划不存在") from exc
    except Exception as exc:
        db.rollback()
        raise HTTPException(500, "暂时无法确认结果，请刷新计划进度后再操作") from exc
    
    # 获取更新后的计划状态
    plan = db.query(BettingPlan).filter(BettingPlan.id == plan_id).first()
    
    return {
        "success": result.success,
        "plan_id": result.plan_id,
        "status": plan.status.value if plan else "cancelled",
        "refunded_amount": result.refunded_amount,
        "transferred_amount": result.transferred_amount,
        "message": result.message
    }


@router.get("/users/{user_id}/plans", response_model=List[PlanResponse])
def get_user_plans(
    user_id: str,
    status: Optional[PlanStatus] = Query(None, description="计划状态筛选"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    获取用户的计划列表
    
    - **user_id**: 用户 ID
    - **status**: 状态筛选 (可选)
    - **limit**: 返回数量限制 (默认 50)
    - **offset**: 偏移量 (默认 0)
    """
    # 权限验证
    if user_id != current_user_id:
        from fastapi import HTTPException, status as http_status
        raise HTTPException(
            status_code=http_status.HTTP_403_FORBIDDEN,
            detail="无权限查看其他用户的计划"
        )
    
    return BettingPlanService.get_user_plans(db, user_id, status, limit, offset)


@router.get("/users/{user_id}/statistics")
def get_user_statistics(
    user_id: str,
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    获取用户的计划统计信息
    
    - **user_id**: 用户 ID
    
    返回：
    - active_plans_count: 进行中的计划数量
    - pending_plans_count: 待接受的计划数量
    - waiting_double_check_count: 待二次确认的计划数量
    - completed_plans_count: 已完成的计划数量
    - total_check_in_days: 累计打卡天数
    """
    # 权限验证
    if user_id != current_user_id:
        from fastapi import HTTPException, status as http_status
        raise HTTPException(
            status_code=http_status.HTTP_403_FORBIDDEN,
            detail="无权限查看其他用户的统计信息"
        )
    
    from app.models.check_in import CheckIn
    from sqlalchemy import func
    
    # 统计各状态的计划数量
    active_count = db.query(BettingPlan).filter(
        ((BettingPlan.creator_id == user_id) | (BettingPlan.participant_id == user_id)),
        BettingPlan.status == PlanStatus.ACTIVE
    ).count()
    
    # 统计待处理计划：包括自己创建的pending计划和被邀请的所有未处理计划
    from app.models.invitation import Invitation, InvitationStatus
    invited_pending_count = db.query(Invitation).filter(
        Invitation.invitee_id == user_id,
        Invitation.status.in_([InvitationStatus.PENDING, InvitationStatus.VIEWED])
    ).count()
    
    own_pending_count = db.query(BettingPlan).filter(
        ((BettingPlan.creator_id == user_id) | (BettingPlan.participant_id == user_id)),
        BettingPlan.status == PlanStatus.PENDING
    ).count()
    
    pending_count = own_pending_count + invited_pending_count
    
    waiting_double_check_count = db.query(BettingPlan).filter(
        ((BettingPlan.creator_id == user_id) | (BettingPlan.participant_id == user_id)),
        BettingPlan.status == PlanStatus.WAITING_DOUBLE_CHECK
    ).count()
    
    completed_count = db.query(BettingPlan).filter(
        ((BettingPlan.creator_id == user_id) | (BettingPlan.participant_id == user_id)),
        BettingPlan.status == PlanStatus.COMPLETED
    ).count()
    
    # 统计打卡天数（去重）
    total_check_in_days = db.query(func.count(func.distinct(CheckIn.check_in_date))).filter(
        CheckIn.user_id == user_id
    ).scalar() or 0
    
    return {
        "active_plans_count": active_count,
        "pending_plans_count": pending_count,
        "waiting_double_check_count": waiting_double_check_count,
        "completed_plans_count": completed_count,
        "total_check_in_days": total_check_in_days
    }


class DoubleCheckRequest(BaseModel):
    action: str  # "confirm" 或 "cancel"
    comment: Optional[str] = None


@router.post("/{plan_id}/doublecheck", response_model=PlanResponse | dict[str, str])
def doublecheck_plan(
    plan_id: str,
    request: DoubleCheckRequest,
    current_user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    双重确认接口（创建者在被邀请方接受后确认或撤销）
    - action: "confirm" | "cancel"
    """
    action = request.action.lower()
    if action == "confirm":
        plan = BettingPlanService.confirm_plan(db, plan_id, current_user_id)
        _record_plan_activation_for_members(db, plan_id, current_user_id)
        db.commit()
        return plan
    elif action == "cancel":
        return BettingPlanService.cancel_plan(db, plan_id, current_user_id, waiting_only=True)
    elif action == "reject":
        return BettingPlanService.reject_plan(db, plan_id, current_user_id)
    else:
        from fastapi import HTTPException, status as http_status
        raise HTTPException(status_code=http_status.HTTP_400_BAD_REQUEST, detail="未知的 action 值")
