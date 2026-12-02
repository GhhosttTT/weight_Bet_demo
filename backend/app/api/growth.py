"""增长归因与分享预览接口。"""
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from html import escape
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.database import get_db
from app.middleware.auth import get_current_user_id
from app.models.betting_plan import BettingPlan
from app.models.growth_event import GrowthEvent

router = APIRouter()
ALLOWED_EVENTS = {
    "share_created", "share_clicked", "landing_viewed", "register_started",
    "register_completed", "plan_created", "first_check_in", "first_charge",
    "invite_sent", "invite_accepted",
}


class GrowthEventRequest(BaseModel):
    event_name: str = Field(min_length=3, max_length=50)
    source: Optional[str] = Field(default=None, max_length=50)
    campaign: Optional[str] = Field(default=None, max_length=100)
    referral_code: Optional[str] = Field(default=None, max_length=100)
    anonymous_id: Optional[str] = Field(default=None, max_length=100)
    metadata: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("event_name")
    @classmethod
    def validate_event_name(cls, value: str) -> str:
        if value not in ALLOWED_EVENTS:
            raise ValueError("不支持的增长事件")
        return value


@router.post("/events")
def record_event(
    request: GrowthEventRequest,
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
):
    payload = request.model_dump()
    event = GrowthEvent(id=str(uuid4()), user_id=user_id, event_metadata=payload.pop("metadata"), **payload)
    db.add(event)
    db.commit()
    return {"id": event.id, "event_name": event.event_name, "recorded_at": event.created_at or datetime.now(timezone.utc)}


@router.post("/public-events")
def record_public_event(request: GrowthEventRequest, db: Session = Depends(get_db)):
    """记录未登录用户的分享页访问；只允许匿名归因字段，不接受用户身份。"""
    payload = request.model_dump()
    event = GrowthEvent(id=str(uuid4()), user_id=None, event_metadata=payload.pop("metadata"), **payload)
    db.add(event)
    db.commit()
    return {"id": event.id, "event_name": event.event_name}


@router.get("/public-plans/{plan_id}")
def get_public_plan(plan_id: str, db: Session = Depends(get_db)):
    plan = db.query(BettingPlan).filter(
        BettingPlan.id == plan_id,
        BettingPlan.share_enabled.is_(True),
    ).first()
    if not plan:
        raise HTTPException(status_code=404, detail="分享内容不存在或已关闭")
    return {
        "id": plan.id,
        "status": plan.status.value,
        "start_date": plan.start_date,
        "end_date": plan.end_date,
        "description": plan.description,
        "target_weight_loss": plan.creator_target_weight_loss,
        "bet_amount": plan.bet_amount,
    }


@router.get("/public-plans/{plan_id}/landing", response_class=HTMLResponse)
def get_public_plan_landing(plan_id: str, db: Session = Depends(get_db)):
    plan = db.query(BettingPlan).filter(
        BettingPlan.id == plan_id,
        BettingPlan.share_enabled.is_(True),
    ).first()
    if not plan:
        raise HTTPException(status_code=404, detail="分享内容不存在或已关闭")
    description = escape(plan.description or "发起一场对自己负责的减重挑战")
    status_text = escape(plan.status.value)
    target = escape(f"{plan.creator_target_weight_loss:.1f} kg")
    return f"""<!doctype html><html lang='zh-CN'><meta charset='utf-8'>
<meta name='viewport' content='width=device-width,initial-scale=1'><title>Weight Bet 减重挑战</title>
<style>body{{margin:0;background:#f7f4ef;color:#24302b;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif}}main{{max-width:560px;margin:10vh auto;padding:32px 24px}}.card{{background:#fff;border-radius:24px;padding:30px;box-shadow:0 18px 50px #24302b18}}.eyebrow{{color:#c96f4a;letter-spacing:.12em;font-size:12px;font-weight:700}}h1{{font-size:32px;margin:12px 0}}p{{line-height:1.7;color:#66736d}}.goal{{font-size:28px;font-weight:700;color:#c96f4a;margin:24px 0}}a{{display:block;text-align:center;background:#24302b;color:#fff;text-decoration:none;padding:14px;border-radius:14px;margin-top:24px}}</style>
<main><section class='card'><div class='eyebrow'>WEIGHT BET / CHALLENGE</div><h1>一起完成这场减重挑战</h1><p>{description}</p><div class='goal'>目标减重 {target}</div><p>当前状态：{status_text}</p><a href='https://weightbet.app'>打开 Weight Bet，创建你的挑战</a></section></main></html>"""
