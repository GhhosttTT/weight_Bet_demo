"""平台后台管理 API。所有路由都要求数据库中的 admin 角色。"""
from datetime import datetime, timedelta, timezone
from typing import List, Optional
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.middleware.auth import get_current_admin
from app.models.user import User
from app.models.betting_plan import BettingPlan, PlanStatus
from app.models.invitation import Invitation, InvitationStatus
from app.models.check_in import CheckIn, ReviewStatus
from app.models.dispute import Dispute, DisputeStatus
from app.models.settlement import Settlement
from app.models.transaction import Transaction, TransactionStatus, TransactionType
from app.models.balance import Balance
from app.models.audit_log import AuditLog
from app.models.platform_ledger import PlatformLedgerEntry
from app.models.growth_event import GrowthEvent
from app.schemas.admin import AdminCheckInReview, AdminDisputeUpdate, AdminDisputeRefund, AdminUserRow
from app.services.payment_service import PaymentService
from app.services.stripe_payment_service import StripePaymentService
from app.config import settings
from app.services.stripe_payout_service import StripePayoutService
from app.services.notification_service import NotificationService
from app.logger import get_logger

router = APIRouter()
logger = get_logger()


@router.get("/dashboard")
def dashboard(_: User = Depends(get_current_admin), db: Session = Depends(get_db)):
    """返回后台首页需要的关键业务计数。"""
    now = datetime.now(timezone.utc)
    return {
        "users": db.query(func.count(User.id)).scalar() or 0,
        "active_plans": db.query(func.count(BettingPlan.id)).filter(
            BettingPlan.status == PlanStatus.ACTIVE
        ).scalar() or 0,
        "pending_check_ins": db.query(func.count(CheckIn.id)).filter(
            CheckIn.review_status == ReviewStatus.PENDING
        ).scalar() or 0,
        "pending_disputes": db.query(func.count(Dispute.id)).filter(
            Dispute.status.in_([DisputeStatus.PENDING, DisputeStatus.UNDER_REVIEW])
        ).scalar() or 0,
        "overdue_disputes": db.query(func.count(Dispute.id)).filter(
            Dispute.status.in_([DisputeStatus.PENDING, DisputeStatus.UNDER_REVIEW]),
            Dispute.review_due_at.isnot(None),
            Dispute.review_due_at < now,
        ).scalar() or 0,
        "settlements": db.query(func.count(Settlement.id)).scalar() or 0,
        "pending_payouts": db.query(func.count(Transaction.id)).filter(
            Transaction.type == TransactionType.WITHDRAW,
            Transaction.status == TransactionStatus.PENDING,
        ).scalar() or 0,
        "growth_events": db.query(func.count(GrowthEvent.id)).scalar() or 0,
        "updated_at": datetime.utcnow(),
    }


@router.get("/growth/summary")
def growth_summary(
    days: int = Query(30, ge=1, le=365),
    _: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    since = datetime.utcnow() - timedelta(days=days)
    rows = db.query(GrowthEvent.event_name, GrowthEvent.source, func.count(GrowthEvent.id)).filter(
        GrowthEvent.created_at >= since
    ).group_by(GrowthEvent.event_name, GrowthEvent.source).order_by(func.count(GrowthEvent.id).desc()).all()
    return {"days": days, "events": [{"event_name": name, "source": source or "unknown", "count": count} for name, source, count in rows]}


@router.get("/growth/events")
def growth_events(
    days: int = Query(30, ge=1, le=365),
    event_name: Optional[str] = Query(None, max_length=50),
    source: Optional[str] = Query(None, max_length=50),
    referral_code: Optional[str] = Query(None, max_length=100),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """让运营按样本追踪增长链路，返回最小必要归因字段。"""
    since = datetime.utcnow() - timedelta(days=days)
    query = db.query(GrowthEvent).filter(GrowthEvent.created_at >= since)
    if event_name:
        query = query.filter(GrowthEvent.event_name == event_name)
    if source:
        query = query.filter(GrowthEvent.source == source)
    if referral_code:
        query = query.filter(GrowthEvent.referral_code == referral_code)
    rows = query.order_by(GrowthEvent.created_at.desc()).offset(offset).limit(limit).all()
    return [
        {
            "id": item.id,
            "event_name": item.event_name,
            "source": item.source or "unknown",
            "campaign": item.campaign,
            "referral_code": item.referral_code,
            "anonymous_id": item.anonymous_id,
            "user_id": item.user_id,
            "metadata": item.event_metadata or {},
            "created_at": item.created_at,
        }
        for item in rows
    ]


@router.get("/growth/funnel")
def growth_funnel(
    days: int = Query(30, ge=1, le=365),
    _: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    since = datetime.utcnow() - timedelta(days=days)
    def distinct_referral_count(event_name: str) -> int:
        return db.query(func.count(func.distinct(GrowthEvent.referral_code))).filter(
            GrowthEvent.event_name == event_name,
            GrowthEvent.created_at >= since,
            GrowthEvent.referral_code.isnot(None),
        ).scalar() or 0

    def distinct_referred_user_count(event_name: str) -> int:
        return db.query(func.count(func.distinct(GrowthEvent.user_id))).filter(
            GrowthEvent.event_name == event_name,
            GrowthEvent.created_at >= since,
            GrowthEvent.referral_code.isnot(None),
        ).scalar() or 0

    stages = {
        "achievement_shared": distinct_referral_count("achievement_shared"),
        "share_clicked": distinct_referral_count("share_clicked"),
        "landing_viewed": distinct_referral_count("landing_viewed"),
        "support_clicked": distinct_referral_count("support_clicked"),
        "cta_clicked": distinct_referral_count("cta_clicked"),
        "register_started": distinct_referral_count("register_started"),
        "register_completed": distinct_referred_user_count("register_completed"),
        "first_charge": distinct_referred_user_count("first_charge"),
        "first_plan_created": distinct_referred_user_count("first_plan_created"),
        "invite_sent": distinct_referred_user_count("invite_sent"),
        "invite_accepted": distinct_referred_user_count("invite_accepted"),
        "first_plan_joined": distinct_referred_user_count("first_plan_joined"),
        "plan_activated": distinct_referred_user_count("plan_activated"),
        "first_check_in": distinct_referred_user_count("first_check_in"),
    }
    share_funnel_stages = {
        key: stages[key] for key in (
            "achievement_shared", "share_clicked", "landing_viewed", "support_clicked",
            "cta_clicked", "register_started",
        )
    }
    user_funnel_stages = {
        key: stages[key] for key in (
            "register_completed", "first_charge", "first_plan_created", "invite_sent", "invite_accepted", "first_plan_joined", "plan_activated", "first_check_in",
        )
    }

    # 固定同一批“本周期通过成果分享注册”的用户，避免跨时间窗口拼接转化率。
    cohort_registrations = db.query(
        GrowthEvent.user_id, func.min(GrowthEvent.created_at).label("registered_at")
    ).filter(
        GrowthEvent.event_name == "register_completed",
        GrowthEvent.created_at >= since,
        GrowthEvent.referral_code.isnot(None),
        GrowthEvent.user_id.isnot(None),
    ).group_by(GrowthEvent.user_id).all()
    cohort_registered_at = {user_id: registered_at for user_id, registered_at in cohort_registrations}
    cohort_stages = {"register_completed": len(cohort_registered_at)}
    for event_name in ("first_charge", "first_plan_created", "invite_sent", "invite_accepted", "first_plan_joined", "plan_activated", "first_check_in"):
        matched_users = set()
        if cohort_registered_at:
            rows = db.query(GrowthEvent.user_id, GrowthEvent.created_at).filter(
                GrowthEvent.event_name == event_name,
                GrowthEvent.user_id.in_(cohort_registered_at.keys()),
                GrowthEvent.created_at >= since,
            ).all()
            matched_users = {
                user_id for user_id, created_at in rows
                if created_at >= cohort_registered_at[user_id]
            }
        cohort_stages[event_name] = len(matched_users)

    def conversion_rates_for(stage_values: dict) -> dict:
        names = list(stage_values)
        rates = {}
        for index, stage in enumerate(names):
            if index == 0:
                rates[stage] = 100.0 if stage_values[stage] else 0.0
                continue
            previous = stage_values[names[index - 1]]
            rates[stage] = round(stage_values[stage] * 100 / previous, 1) if previous else 0.0
        return rates

    def conversion_rates_from_anchor(stage_values: dict, anchor: str) -> dict:
        anchor_count = stage_values.get(anchor, 0)
        return {
            stage: round(value * 100 / anchor_count, 1) if anchor_count else 0.0
            for stage, value in stage_values.items()
        }

    core_funnel = [
        "achievement_shared", "share_clicked", "landing_viewed", "cta_clicked",
        "register_started", "register_completed", "first_charge", "first_plan_created", "invite_sent", "invite_accepted", "first_plan_joined", "plan_activated", "first_check_in",
    ]
    conversion_rates = {}
    for index, stage in enumerate(core_funnel):
        if index == 0:
            conversion_rates[stage] = 100.0 if stages[stage] else 0.0
            continue
        previous = stages[core_funnel[index - 1]]
        conversion_rates[stage] = round(stages[stage] * 100 / previous, 1) if previous else 0.0
    conversion_rates["support_clicked"] = (
        round(stages["support_clicked"] * 100 / stages["landing_viewed"], 1)
        if stages["landing_viewed"] else 0.0
    )
    # 只把已经有完整 7 天观察窗口的被推荐用户纳入分母，避免新注册用户被错误算作未留存。
    retention_cutoff = datetime.utcnow() - timedelta(days=7)
    first_check_ins = db.query(
        GrowthEvent.user_id, func.min(GrowthEvent.created_at).label("first_check_in_at")
    ).filter(
        GrowthEvent.event_name == "first_check_in",
        GrowthEvent.created_at >= since,
        GrowthEvent.created_at <= retention_cutoff,
        GrowthEvent.referral_code.isnot(None),
        GrowthEvent.user_id.isnot(None),
    ).group_by(GrowthEvent.user_id).all()
    returned_7d = 0
    for referred_user_id, first_check_in_at in first_check_ins:
        if db.query(CheckIn.id).filter(
            CheckIn.user_id == referred_user_id,
            CheckIn.created_at >= first_check_in_at + timedelta(days=7),
        ).first():
            returned_7d += 1
    retention = {
        "eligible_7d_users": len(first_check_ins),
        "returned_7d_users": returned_7d,
        "rate": round(returned_7d * 100 / len(first_check_ins), 1) if first_check_ins else 0.0,
    }
    registered_users = user_funnel_stages["register_completed"]
    shared_results = share_funnel_stages["achievement_shared"]
    return {
        "days": days,
        # stages/conversion_rates 保留兼容性；新增两个明确口径的漏斗，避免把分享码和用户混为同一分母。
        "stages": stages,
        "conversion_rates": conversion_rates,
        "share_funnel": {
            "unit": "unique_referral_code",
            "stages": share_funnel_stages,
            "conversion_rates": conversion_rates_for(share_funnel_stages),
        },
        "user_funnel": {
            "unit": "unique_user_id",
            "stages": user_funnel_stages,
            "conversion_rates": conversion_rates_from_anchor(user_funnel_stages, "register_completed"),
            "conversion_basis": "register_completed",
        },
        "cohort_funnel": {
            "unit": "unique_user_id",
            "cohort": "register_completed_with_referral",
            "stages": cohort_stages,
            "conversion_rates": conversion_rates_from_anchor(cohort_stages, "register_completed"),
            "conversion_basis": "register_completed",
        },
        "cross_funnel": {
            "registered_users_per_share": round(registered_users / shared_results, 2) if shared_results else 0.0,
        },
        "retention": retention,
    }


@router.get("/growth/funnel/by-source")
def growth_funnel_by_source(
    days: int = Query(30, ge=1, le=365),
    _: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """按来源和活动拆分关键增长阶段，帮助运营比较渠道带来的用户质量。"""
    since = datetime.utcnow() - timedelta(days=days)
    dimensions = db.query(GrowthEvent.source, GrowthEvent.campaign).filter(
        GrowthEvent.created_at >= since,
        GrowthEvent.source.isnot(None),
    ).distinct().all()
    rows = []
    for source, campaign in dimensions:
        def dimension_filter(query):
            query = query.filter(GrowthEvent.source == source)
            if campaign is None:
                return query.filter(GrowthEvent.campaign.is_(None))
            return query.filter(GrowthEvent.campaign == campaign)

        def share_count(event_name: str) -> int:
            return dimension_filter(db.query(func.count(func.distinct(GrowthEvent.referral_code)))).filter(
                GrowthEvent.event_name == event_name,
                GrowthEvent.referral_code.isnot(None),
            ).scalar() or 0

        def user_count(event_name: str) -> int:
            return dimension_filter(db.query(func.count(func.distinct(GrowthEvent.user_id)))).filter(
                GrowthEvent.event_name == event_name,
                GrowthEvent.user_id.isnot(None),
                GrowthEvent.referral_code.isnot(None),
            ).scalar() or 0

        stages = {
            "achievement_shared": share_count("achievement_shared"),
            "share_clicked": share_count("share_clicked"),
            "landing_viewed": share_count("landing_viewed"),
            "cta_clicked": share_count("cta_clicked"),
            "register_started": share_count("register_started"),
            "register_completed": user_count("register_completed"),
            "first_charge": user_count("first_charge"),
            "first_plan_created": user_count("first_plan_created"),
            "invite_sent": user_count("invite_sent"),
            "invite_accepted": user_count("invite_accepted"),
            "first_plan_joined": user_count("first_plan_joined"),
            "plan_activated": user_count("plan_activated"),
            "first_check_in": user_count("first_check_in"),
        }
        funnel_order = list(stages)
        rates = {}
        for index, name in enumerate(funnel_order):
            if index == 0:
                rates[name] = 100.0 if stages[name] else 0.0
                continue
            previous = stages[funnel_order[index - 1]]
            rates[name] = round(stages[name] * 100 / previous, 1) if previous else 0.0
        rows.append({
            "source": source,
            "campaign": campaign or "unknown",
            "stages": stages,
            "conversion_rates": rates,
        })
    return {"days": days, "rows": rows}


@router.get("/growth/funnel/by-share")
def growth_funnel_by_share(
    days: int = Query(30, ge=1, le=365),
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """按具体成果分享令牌展示增长阶段，支持运营定位高转化成果。"""
    since = datetime.utcnow() - timedelta(days=days)
    tokens = [row[0] for row in db.query(GrowthEvent.referral_code).filter(
        GrowthEvent.event_name == "achievement_shared",
        GrowthEvent.referral_code.isnot(None),
        GrowthEvent.created_at >= since,
    ).group_by(GrowthEvent.referral_code).order_by(func.max(GrowthEvent.created_at).desc()).offset(offset).limit(limit).all()]
    if not tokens:
        return {"days": days, "offset": offset, "limit": limit, "rows": []}
    token_set = set(tokens)
    shared_events = db.query(GrowthEvent).filter(
        GrowthEvent.event_name == "achievement_shared",
        GrowthEvent.referral_code.in_(token_set),
    ).order_by(GrowthEvent.created_at.asc()).all()
    first_events = {}
    for event in shared_events:
        first_events.setdefault(event.referral_code, event)
    funnel_events = db.query(GrowthEvent).filter(
        GrowthEvent.referral_code.in_(token_set),
        GrowthEvent.created_at >= since,
        GrowthEvent.event_name.in_([
            "share_clicked", "landing_viewed", "cta_clicked", "register_completed",
            "first_charge", "first_plan_created", "invite_sent", "invite_accepted", "first_plan_joined", "plan_activated", "first_check_in",
        ]),
    ).all()
    dimensions = {token: {name: set() for name in (
        "share_clicked", "landing_viewed", "cta_clicked", "register_completed",
        "first_charge", "first_plan_created", "invite_sent", "invite_accepted", "first_plan_joined", "plan_activated", "first_check_in",
    )} for token in token_set}
    for event in funnel_events:
        identity = event.anonymous_id if event.event_name in {"share_clicked", "landing_viewed", "cta_clicked"} else event.user_id
        if identity:
            dimensions[event.referral_code][event.event_name].add(identity)
    rows = []
    for token in tokens:
        first_event = first_events.get(token)
        stages = {name: len(values) for name, values in dimensions[token].items()}
        anchor = stages["register_completed"]
        rows.append({
            "referral_code": token,
            "source": first_event.source if first_event else None,
            "campaign": first_event.campaign if first_event and first_event.campaign else "unknown",
            "created_at": first_event.created_at if first_event else None,
            "stages": stages,
            "registered_to_charge_rate": round(stages["first_charge"] * 100 / anchor, 1) if anchor else 0.0,
            "registered_to_plan_rate": round(stages["first_plan_created"] * 100 / anchor, 1) if anchor else 0.0,
            "registered_to_check_in_rate": round(stages["first_check_in"] * 100 / anchor, 1) if anchor else 0.0,
        })
    rows.sort(key=lambda item: (item["stages"]["register_completed"], item["stages"]["landing_viewed"]), reverse=True)
    return {"days": days, "offset": offset, "limit": limit, "rows": rows}


@router.get("/users", response_model=List[AdminUserRow])
def list_users(
    q: Optional[str] = Query(None, max_length=100),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    _: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    query = db.query(User).order_by(User.created_at.desc())
    if q:
        term = f"%{q.strip()}%"
        query = query.filter(or_(User.email.ilike(term), User.nickname.ilike(term)))
    return query.offset(offset).limit(limit).all()


@router.get("/plans")
def list_plans(
    plan_status: Optional[PlanStatus] = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    _: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    query = db.query(BettingPlan).order_by(BettingPlan.created_at.desc())
    if plan_status:
        query = query.filter(BettingPlan.status == plan_status)
    plans = query.offset(offset).limit(limit).all()
    return [
        {
            "id": plan.id,
            "status": plan.status.value,
            "bet_amount": plan.bet_amount,
            "creator_id": plan.creator_id,
            "participant_id": plan.participant_id,
            "start_date": plan.start_date,
            "end_date": plan.end_date,
            "created_at": plan.created_at,
        }
        for plan in plans
    ]


@router.get("/invitations")
def list_invitations(
    invitation_status: Optional[InvitationStatus] = Query(None, alias="status"),
    delivery_status: Optional[str] = Query(None, max_length=30),
    invitee_email: Optional[str] = Query(None, max_length=255),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    _: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """查看邀请生命周期和真实投递状态，不暴露完整邀请令牌。"""
    query = db.query(Invitation).order_by(Invitation.sent_at.desc())
    if invitation_status:
        query = query.filter(Invitation.status == invitation_status)
    if delivery_status:
        query = query.filter(Invitation.delivery_status == delivery_status)
    if invitee_email:
        query = query.filter(Invitation.invitee_email.ilike(f"%{invitee_email.strip()}%"))
    rows = query.offset(offset).limit(limit).all()
    return [
        {
            "invitation_id": item.id,
            "plan_id": item.plan_id,
            "inviter_id": item.inviter_id,
            "invitee_email": item.invitee_email,
            "invitee_id": item.invitee_id,
            "status": item.status.value,
            "delivery_status": item.delivery_status,
            "delivery_attempted_at": item.delivery_attempted_at,
            "delivery_error": item.delivery_error,
            "sent_at": item.sent_at,
            "responded_at": item.responded_at,
        }
        for item in rows
    ]


@router.get("/check-ins/pending")
def list_pending_check_ins(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    _: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    records = db.query(CheckIn).filter(
        CheckIn.review_status == ReviewStatus.PENDING
    ).order_by(CheckIn.check_in_date.asc()).offset(offset).limit(limit).all()
    return [
        {
            "id": item.id,
            "plan_id": item.plan_id,
            "user_id": item.user_id,
            "weight": item.weight,
            "check_in_date": item.check_in_date,
            "photo_url": item.photo_url,
            "note": item.note,
            "review_status": item.review_status.value,
        }
        for item in records
    ]


@router.patch("/check-ins/{check_in_id}/review")
def review_check_in(
    check_in_id: str,
    request: AdminCheckInReview,
    admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    record = db.query(CheckIn).filter(CheckIn.id == check_in_id).first()
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="打卡记录不存在")
    if record.review_status != ReviewStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="只有待审核打卡可以处理"
        )
    record.review_status = request.review_status
    record.reviewer_id = admin.id
    record.review_comment = request.review_comment
    db.add(AuditLog(
        id=str(uuid.uuid4()),
        user_id=admin.id,
        action="admin.review_check_in",
        resource_type="check_in",
        resource_id=check_in_id,
        details={"review_status": request.review_status.value},
    ))
    db.commit()
    db.refresh(record)
    return {"id": record.id, "review_status": record.review_status.value}


def _is_dispute_overdue(dispute: Dispute, now: datetime) -> bool:
    due = dispute.review_due_at
    if due is None or dispute.status not in (DisputeStatus.PENDING, DisputeStatus.UNDER_REVIEW):
        return False
    # SQLite strips offsets from DateTime values; the service writes UTC.
    # PostgreSQL returns a database-provided offset. Keep that instant intact.
    if due.tzinfo is None:
        due = due.replace(tzinfo=timezone.utc)
    return due < now


@router.get("/disputes")
def list_disputes(
    dispute_status: Optional[DisputeStatus] = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    _: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    query = db.query(Dispute).order_by(Dispute.created_at.desc())
    if dispute_status:
        query = query.filter(Dispute.status == dispute_status)
    records = query.offset(offset).limit(limit).all()
    now = datetime.now(timezone.utc)
    return [
        {
            "id": item.id,
            "settlement_id": item.settlement_id,
            "user_id": item.user_id,
            "reason": item.reason,
            "description": item.description,
            "status": item.status.value,
            "admin_notes": item.admin_notes,
            "resolved_by": item.resolved_by,
            "created_at": item.created_at,
            "resolved_at": item.resolved_at,
            "review_due_at": item.review_due_at,
            "is_overdue": _is_dispute_overdue(item, now),
            "refund_amount": item.refund_amount,
            "refund_transaction_id": item.refund_transaction_id,
            "refund_method": item.refund_method,
            "refund_source_transaction_id": item.refund_source_transaction_id,
            "external_refund_id": item.external_refund_id,
            "refund_status": item.refund_status,
            "refunded_at": item.refunded_at,
        }
        for item in records
    ]


@router.patch("/disputes/{dispute_id}")
def update_dispute(
    dispute_id: str,
    request: AdminDisputeUpdate,
    admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    # Serialize terminal decisions and compensation on the same dispute row
    # before validating the state transition.
    dispute = db.query(Dispute).filter(Dispute.id == dispute_id).with_for_update().first()
    if not dispute:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="争议记录不存在")
    allowed_transitions = {
        DisputeStatus.PENDING: {DisputeStatus.UNDER_REVIEW, DisputeStatus.RESOLVED, DisputeStatus.REJECTED},
        DisputeStatus.UNDER_REVIEW: {DisputeStatus.RESOLVED, DisputeStatus.REJECTED},
        DisputeStatus.RESOLVED: set(),
        DisputeStatus.REJECTED: set(),
    }
    if request.status not in allowed_transitions[dispute.status]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"争议状态不能从 {dispute.status.value} 变更为 {request.status.value}"
        )
    dispute.status = request.status
    dispute.admin_notes = request.admin_notes
    dispute.resolved_by = admin.id if request.status in (DisputeStatus.RESOLVED, DisputeStatus.REJECTED) else None
    dispute.resolved_at = datetime.utcnow() if dispute.resolved_by else None
    db.add(AuditLog(
        id=str(uuid.uuid4()),
        user_id=admin.id,
        action="admin.update_dispute",
        resource_type="dispute",
        resource_id=dispute_id,
        details={"status": request.status.value},
    ))
    db.commit()
    db.refresh(dispute)
    try:
        NotificationService.send_dispute_status_notification(
            db,
            dispute.user_id,
            dispute.id,
            dispute.settlement_id,
            dispute.status.value,
            dispute.admin_notes,
            dispute.settlement.plan_id if dispute.settlement else None,
            request.status == DisputeStatus.RESOLVED and dispute.refund_transaction_id is None,
        )
    except Exception as error:
        logger.error("Failed to notify user after dispute update {}: {}", dispute.id, error)
    return {"id": dispute.id, "status": dispute.status.value, "resolved_by": dispute.resolved_by}


@router.post("/disputes/{dispute_id}/refund")
def refund_dispute(
    dispute_id: str,
    request: AdminDisputeRefund,
    admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """为已解决争议执行一次性站内补偿或 Stripe 原路退款。"""
    dispute = db.query(Dispute).filter(Dispute.id == dispute_id).with_for_update().first()
    if not dispute:
        raise HTTPException(status_code=404, detail="争议记录不存在")
    if dispute.status != DisputeStatus.RESOLVED:
        raise HTTPException(status_code=409, detail="只有已解决的争议可以退款，请先完成审核")
    if dispute.refund_method == "stripe_original" and dispute.refund_status == "pending":
        raise HTTPException(status_code=409, detail="Stripe 原路退款仍在处理中，确认失败前不能切换站内补偿")
    if dispute.refund_transaction_id and not (
        dispute.refund_method == "stripe_original" and dispute.refund_status == "failed"
    ):
        return {
            "id": dispute.id,
            "status": "already_refunded",
            "amount": dispute.refund_amount,
            "transaction_id": dispute.refund_transaction_id,
        }
    if dispute.external_refund_id and dispute.refund_status != "failed":
        return {
            "id": dispute.id,
            "status": "already_refunded",
            "amount": dispute.refund_amount,
            "refund_id": dispute.external_refund_id,
            "refund_status": dispute.refund_status,
        }

    reason = request.reason.strip()
    if len(reason) < 10:
        raise HTTPException(status_code=422, detail="补偿原因至少需要 10 个字")
    amount = PaymentService._normalize_amount(request.amount)
    if amount is None:
        raise HTTPException(status_code=422, detail="退款金额必须至少为 0.01")
    if amount > PaymentService._normalize_amount(settings.ADMIN_MAX_REFUND_AMOUNT):
        raise HTTPException(status_code=422, detail=f"单笔补偿不能超过 {settings.ADMIN_MAX_REFUND_AMOUNT:.2f} 元")
    if dispute.refund_status == "failed" and request.method == "stripe_original":
        raise HTTPException(status_code=409, detail="上一次 Stripe 原路退款失败，请改用站内补偿或人工核查后重试")

    settlement = db.query(Settlement).filter(Settlement.id == dispute.settlement_id).first()
    if not settlement:
        raise HTTPException(status_code=409, detail="关联结算不存在，无法安全退款")
    plan = db.query(BettingPlan).filter(BettingPlan.id == settlement.plan_id).first()
    if not plan:
        raise HTTPException(status_code=409, detail="关联计划不存在，无法安全退款")
    # 投诉补偿属于该计划的资金纠错，不能超过单个用户实际投入的赌金；
    # 原路退款还会继续受原充值交易金额限制。
    if float(amount) > float(plan.bet_amount):
        raise HTTPException(
            status_code=422,
            detail=f"投诉补偿不能超过该计划赌金 {float(plan.bet_amount):.2f} 元",
        )

    source_transaction = None
    if request.method == "stripe_original":
        if not request.source_transaction_id:
            raise HTTPException(status_code=422, detail="原路退款必须指定原充值交易")
        source_transaction = db.query(Transaction).filter(
            Transaction.id == request.source_transaction_id,
            Transaction.user_id == dispute.user_id,
            Transaction.type == TransactionType.CHARGE,
            Transaction.status == TransactionStatus.COMPLETED,
        ).with_for_update().first()
        if not source_transaction or not source_transaction.external_payment_id:
            raise HTTPException(status_code=409, detail="原充值交易不存在、未完成或缺少 Stripe PaymentIntent")
        if float(amount) > float(source_transaction.amount):
            raise HTTPException(status_code=422, detail="原路退款金额不能超过原充值金额")
        prior_refund = db.query(Transaction).filter(
            Transaction.user_id == dispute.user_id,
            Transaction.type == TransactionType.REFUND,
            Transaction.related_plan_id == settlement.plan_id,
            Transaction.external_payment_id.isnot(None),
            Transaction.status != TransactionStatus.FAILED,
        ).first()
        if prior_refund:
            raise HTTPException(status_code=409, detail="该结算已经存在原路退款记录")
        stripe_result = StripePaymentService.create_refund(
            source_transaction.external_payment_id,
            float(amount),
            f"admin-dispute-refund:{dispute.id}",
        )
        transaction_id = str(uuid.uuid4())
        now = datetime.utcnow()
        db.add(Transaction(
            id=transaction_id, user_id=dispute.user_id, type=TransactionType.REFUND,
            amount=float(amount), status=(TransactionStatus.COMPLETED if stripe_result["status"] == "succeeded" else TransactionStatus.PENDING),
            related_plan_id=settlement.plan_id, related_settlement_id=None,
            external_payment_id=stripe_result["id"],
            idempotency_key=f"admin-dispute-refund:{dispute.id}",
            completed_at=now if stripe_result["status"] == "succeeded" else None,
        ))
        dispute.refund_amount = float(amount)
        dispute.refund_transaction_id = transaction_id
        dispute.refund_method = request.method
        dispute.refund_source_transaction_id = source_transaction.id
        dispute.external_refund_id = stripe_result["id"]
        dispute.refund_status = stripe_result["status"]
        dispute.refund_reason = reason
        dispute.refunded_by = admin.id
        dispute.refunded_at = now
        db.add(AuditLog(
            id=str(uuid.uuid4()), user_id=admin.id, action="admin.refund_dispute",
            resource_type="dispute", resource_id=dispute.id,
            details={"amount": float(amount), "reason": reason, "method": request.method,
                     "source_transaction_id": source_transaction.id, "external_refund_id": stripe_result["id"]},
        ))
        db.add(PlatformLedgerEntry(
            id=str(uuid.uuid4()), settlement_id=None, dispute_id=dispute.id,
            amount=-float(amount), entry_type="dispute_refund",
        ))
        try:
            db.commit()
        except Exception:
            db.rollback()
            existing = db.query(Dispute).filter(Dispute.id == dispute_id).first()
            if existing and (existing.refund_transaction_id or existing.external_refund_id):
                return {"id": existing.id, "status": "already_refunded", "amount": existing.refund_amount,
                        "transaction_id": existing.refund_transaction_id, "refund_id": existing.external_refund_id,
                        "refund_status": existing.refund_status}
            raise
        try:
            NotificationService.send_dispute_status_notification(
                db, dispute.user_id, dispute.id, dispute.settlement_id,
                "resolved", f"审核已完成，已发起 Stripe 原路退款 ¥{float(amount):.2f}。{reason}", settlement.plan_id,
            )
        except Exception as error:
            logger.error("Failed to notify user after Stripe dispute refund {}: {}", dispute.id, error)
        return {"id": dispute.id, "status": "refunded", "amount": float(amount),
                "transaction_id": transaction_id, "refund_id": stripe_result["id"],
                "refund_status": stripe_result["status"], "method": request.method}

    balance = db.query(Balance).filter(Balance.user_id == dispute.user_id).with_for_update().first()
    if not balance:
        raise HTTPException(status_code=409, detail="用户账户不存在，无法安全退款")

    transaction_id = str(uuid.uuid4())
    now = datetime.utcnow()
    balance.available_balance = PaymentService._add_money(balance.available_balance, float(amount))
    balance.updated_at = now
    db.add(Transaction(
        id=transaction_id,
        user_id=dispute.user_id,
        type=TransactionType.REFUND,
        amount=float(amount),
        status=TransactionStatus.COMPLETED,
        related_plan_id=settlement.plan_id,
        # 站内补偿不是自动结算释放，不能伪装成 settlement refund。
        related_settlement_id=None,
        idempotency_key=f"admin-dispute-refund:{dispute.id}:balance_credit",
        completed_at=now,
    ))
    dispute.refund_amount = float(amount)
    dispute.refund_transaction_id = transaction_id
    dispute.refund_method = request.method
    dispute.refund_status = "succeeded"
    dispute.refund_reason = reason
    dispute.refunded_by = admin.id
    dispute.refunded_at = now
    db.add(AuditLog(
        id=str(uuid.uuid4()),
        user_id=admin.id,
        action="admin.refund_dispute",
        resource_type="dispute",
        resource_id=dispute.id,
        details={"amount": float(amount), "reason": reason, "transaction_id": transaction_id},
    ))
    # 负向平台账本分录用于和用户余额补偿对账，不影响原 settlement fee 分录。
    db.add(PlatformLedgerEntry(
        id=str(uuid.uuid4()),
        settlement_id=None,
        dispute_id=dispute.id,
        amount=-float(amount),
        entry_type="dispute_compensation",
    ))
    try:
        db.commit()
    except Exception:
        db.rollback()
        # 并发下唯一幂等键可能已由另一请求写入，返回已存在的结果。
        existing = db.query(Dispute).filter(Dispute.id == dispute_id).first()
        if existing and existing.refund_transaction_id:
            return {"id": existing.id, "status": "already_refunded", "amount": existing.refund_amount, "transaction_id": existing.refund_transaction_id}
        raise
    try:
        NotificationService.send_dispute_status_notification(
            db, dispute.user_id, dispute.id, dispute.settlement_id,
            "resolved", f"审核已完成，已补偿 ¥{float(amount):.2f}。{reason}", settlement.plan_id,
        )
    except Exception as error:
        logger.error("Failed to notify user after dispute refund {}: {}", dispute.id, error)
    return {"id": dispute.id, "status": "refunded", "amount": float(amount), "transaction_id": transaction_id}


@router.get("/settlements")
def list_settlements(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    _: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    records = db.query(Settlement).order_by(Settlement.settlement_date.desc()).offset(offset).limit(limit).all()
    return [
        {
            "id": item.id,
            "plan_id": item.plan_id,
            "creator_amount": item.creator_amount,
            "participant_amount": item.participant_amount,
            "platform_fee": item.platform_fee,
            "in_arbitration": item.in_arbitration,
            "settlement_date": item.settlement_date,
        }
        for item in records
    ]


@router.get("/transactions")
def list_transactions(
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    records = db.query(Transaction).order_by(Transaction.created_at.desc()).offset(offset).limit(limit).all()
    return [
        {
            "id": item.id,
            "user_id": item.user_id,
            "type": item.type.value,
            "amount": item.amount,
            "status": item.status.value,
            "related_plan_id": item.related_plan_id,
            "related_settlement_id": item.related_settlement_id,
            "external_payment_id": item.external_payment_id,
            "external_transfer_id": item.external_transfer_id,
            "retryable_payout": (
                item.type == TransactionType.WITHDRAW
                and item.status == TransactionStatus.PENDING
                and item.external_payment_id is None
            ),
            "needs_transfer_recovery": (
                item.type == TransactionType.WITHDRAW
                and item.status == TransactionStatus.PENDING
                and item.external_transfer_id is None
                and item.external_payment_id is None
            ),
            "created_at": item.created_at,
        }
        for item in records
    ]


@router.get("/orders")
def list_orders(
    order_type: Optional[TransactionType] = Query(None, alias="type"),
    order_status: Optional[TransactionStatus] = Query(None, alias="status"),
    user_id: Optional[str] = Query(None, min_length=1, max_length=36),
    external_id: Optional[str] = Query(None, max_length=255),
    stage: Optional[str] = Query(None, max_length=30),
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """统一订单视图；每条资金交易都必须能在后台被检索和审计。"""
    # 使用外连接保留每一条资金流水；历史脏数据不能让后台看不到订单。
    query = db.query(Transaction, User).outerjoin(User, User.id == Transaction.user_id)
    if order_type:
        query = query.filter(Transaction.type == order_type)
    if order_status:
        query = query.filter(Transaction.status == order_status)
    if user_id:
        query = query.filter(Transaction.user_id == user_id)
    if external_id:
        query = query.filter(
            or_(
                Transaction.external_payment_id == external_id,
                Transaction.external_transfer_id == external_id,
                Transaction.id == external_id,
            )
        )
    if stage:
        stage_filters = {
            "transfer_pending": and_(
                Transaction.type == TransactionType.WITHDRAW,
                Transaction.status == TransactionStatus.PENDING,
                Transaction.external_transfer_id.is_(None),
            ),
            "payout_pending": and_(
                Transaction.type == TransactionType.WITHDRAW,
                Transaction.status == TransactionStatus.PENDING,
                Transaction.external_transfer_id.isnot(None),
                Transaction.external_payment_id.is_(None),
            ),
            "awaiting_webhook": and_(
                Transaction.type == TransactionType.WITHDRAW,
                Transaction.status == TransactionStatus.PENDING,
                Transaction.external_payment_id.isnot(None),
            ),
            "completed": Transaction.status == TransactionStatus.COMPLETED,
            "failed": Transaction.status == TransactionStatus.FAILED,
        }
        if stage not in stage_filters:
            raise HTTPException(status_code=422, detail="不支持的订单处理阶段")
        query = query.filter(stage_filters[stage])
    rows = query.order_by(Transaction.created_at.desc()).offset(offset).limit(limit).all()
    def order_stage(item: Transaction) -> str:
        if item.type != TransactionType.WITHDRAW:
            return item.status.value
        if item.status == TransactionStatus.FAILED:
            return "failed"
        if not item.external_transfer_id:
            return "transfer_pending"
        if not item.external_payment_id:
            return "payout_pending"
        if item.status == TransactionStatus.COMPLETED:
            return "completed"
        return "awaiting_webhook"

    return [
        {
            "order_id": item.id,
            "user_id": item.user_id,
            "user_email": user.email if user else None,
            "user_nickname": user.nickname if user else None,
            "type": item.type.value,
            "status": item.status.value,
            "stage": order_stage(item),
            "amount": item.amount,
            "related_plan_id": item.related_plan_id,
            "related_settlement_id": item.related_settlement_id,
            "external_payment_id": item.external_payment_id,
            "external_transfer_id": item.external_transfer_id,
            "idempotency_key": item.idempotency_key,
            "created_at": item.created_at,
            "completed_at": item.completed_at,
        }
        for item, user in rows
    ]


@router.get("/payouts/pending")
def list_pending_payouts(
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """列出需要 Stripe Transfer/Payout 恢复的待处理提现。"""
    records = db.query(Transaction).filter(
        Transaction.type == TransactionType.WITHDRAW,
        Transaction.status == TransactionStatus.PENDING,
    ).order_by(Transaction.created_at.asc()).offset(offset).limit(limit).all()
    return [
        {
            "id": item.id,
            "user_id": item.user_id,
            "amount": abs(item.amount),
            "external_transfer_id": item.external_transfer_id,
            "external_payment_id": item.external_payment_id,
            "needs_transfer_recovery": item.external_transfer_id is None,
            "needs_payout_reconciliation": item.external_payment_id is not None,
            "created_at": item.created_at,
        }
        for item in records
    ]


@router.get("/balances")
def list_balances(
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    records = db.query(Balance).order_by(Balance.updated_at.desc()).offset(offset).limit(limit).all()
    return [
        {
            "user_id": item.user_id,
            "available_balance": item.available_balance,
            "frozen_balance": item.frozen_balance,
            "updated_at": item.updated_at,
        }
        for item in records
    ]


@router.get("/audit-logs")
def list_audit_logs(
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    records = db.query(AuditLog).order_by(AuditLog.created_at.desc()).offset(offset).limit(limit).all()
    return [
        {
            "id": item.id,
            "user_id": item.user_id,
            "action": item.action,
            "resource_type": item.resource_type,
            "resource_id": item.resource_id,
            "details": item.details,
            "created_at": item.created_at,
        }
        for item in records
    ]


@router.get("/platform-fees")
def list_platform_fees(
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """列出平台手续费账本，供财务对账使用。"""
    records = db.query(PlatformLedgerEntry).order_by(
        PlatformLedgerEntry.created_at.desc()
    ).offset(offset).limit(limit).all()
    return [
        {
            "id": item.id,
            "settlement_id": item.settlement_id,
            "dispute_id": item.dispute_id,
            "amount": item.amount,
            "entry_type": item.entry_type,
            "created_at": item.created_at,
        }
        for item in records
    ]


@router.post("/payouts/{transaction_id}/retry")
def retry_payout(
    transaction_id: str,
    admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """重试 Transfer 已成功但 Payout 尚未创建的提现。"""
    result = StripePayoutService.retry_pending_payout(db, transaction_id)
    db.add(AuditLog(
        id=str(uuid.uuid4()),
        user_id=admin.id,
        action="retry_payout",
        resource_type="transaction",
        resource_id=transaction_id,
        details=result,
    ))
    db.commit()
    return result


@router.post("/payouts/{transaction_id}/reconcile")
def reconcile_payout(
    transaction_id: str,
    admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """查询 Stripe Payout 状态，恢复丢失 Webhook 导致的 pending 提现。"""
    result = StripePayoutService.reconcile_pending_payout(db, transaction_id)
    db.add(AuditLog(
        id=str(uuid.uuid4()),
        user_id=admin.id,
        action="reconcile_payout",
        resource_type="transaction",
        resource_id=transaction_id,
        details=result,
    ))
    db.commit()
    return result
