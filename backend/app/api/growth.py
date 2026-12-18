"""增长归因与分享预览接口。"""
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from uuid import uuid4
import secrets
from urllib.parse import urlencode
from typing_extensions import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.middleware.auth import get_current_user_id
from app.models.betting_plan import BettingPlan, PlanStatus
from app.models.settlement import Settlement
from app.models.achievement_share import AchievementShare
from app.models.user import DELETED_PASSWORD_HASH, User
from app.config import settings
from app.models.growth_event import GrowthEvent, add_growth_event_once

router = APIRouter()
ALLOWED_EVENTS = {
    "achievement_shared", "share_clicked", "landing_viewed", "support_clicked", "cta_clicked", "register_started",
    "register_completed", "plan_created", "first_plan_created", "first_check_in", "first_charge",
    "invite_sent", "invite_accepted", "first_plan_joined", "plan_activated",
}
PUBLIC_EVENTS = {"landing_viewed", "cta_clicked", "register_started"}
SERVER_OWNED_EVENTS = {
    "achievement_shared", "share_clicked", "support_clicked", "register_completed",
    "first_charge", "first_plan_created", "first_plan_joined", "first_check_in",
    "invite_sent", "invite_accepted", "plan_activated",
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


class SupportRequest(BaseModel):
    # 支持动作必须绑定短期匿名访客标识，才能防止无标识脚本重复制造社会证明。
    anonymous_id: str = Field(min_length=8, max_length=100)
    reaction: str = Field(default="clap", max_length=20)

    @field_validator("reaction")
    @classmethod
    def validate_reaction(cls, value: str) -> str:
        if value not in {"clap"}:
            raise ValueError("不支持的鼓励动作")
        return value


class ShareClickRequest(BaseModel):
    anonymous_id: str = Field(min_length=8, max_length=100)
    source: Optional[str] = Field(default=None, max_length=50)


class CreateResultShareRequest(BaseModel):
    display_mode: Literal["metric", "completion"] = "completion"


@router.post("/events")
def record_event(
    request: GrowthEventRequest,
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
):
    if request.event_name in SERVER_OWNED_EVENTS:
        raise HTTPException(status_code=403, detail="该增长事件只能由服务端业务流程记录")
    payload = request.model_dump()
    event = GrowthEvent(id=str(uuid4()), user_id=user_id, event_metadata=payload.pop("metadata"), **payload)
    db.add(event)
    db.commit()
    return {"id": event.id, "event_name": event.event_name, "recorded_at": event.created_at or datetime.now(timezone.utc)}


@router.post("/public-events")
def record_public_event(request: GrowthEventRequest, db: Session = Depends(get_db)):
    """记录未登录用户的分享页访问；只允许匿名归因字段，不接受用户身份。"""
    if request.event_name not in PUBLIC_EVENTS:
        raise HTTPException(status_code=403, detail="该公开增长事件只能通过专用接口记录")
    payload = request.model_dump()
    if payload.get("referral_code"):
        active_share = db.query(AchievementShare).join(User, User.id == AchievementShare.user_id).filter(
            User.password_hash != DELETED_PASSWORD_HASH,
            AchievementShare.share_token == payload["referral_code"],
            AchievementShare.enabled.is_(True),
            AchievementShare.revoked_at.is_(None),
        ).first()
        if not active_share:
            payload["referral_code"] = None
    # 浏览器重试、返回页面或移动端恢复进程时可能重复发送同一事件。
    # 只对带有有效成果令牌的匿名事件去重，避免 referral_code 为空时把不同访客合并。
    if payload.get("anonymous_id") and payload.get("referral_code") and payload["event_name"] in {
        "landing_viewed", "cta_clicked", "register_started",
    }:
        duplicate = db.query(GrowthEvent.id).filter(
            GrowthEvent.event_name == payload["event_name"],
            GrowthEvent.referral_code == payload["referral_code"],
            GrowthEvent.anonymous_id == payload["anonymous_id"],
        ).first()
        if duplicate:
            return {"id": duplicate[0], "event_name": payload["event_name"], "already_recorded": True}
    event_key = None
    if payload.get("anonymous_id") and payload.get("referral_code") and request.event_name in {
        "landing_viewed", "cta_clicked", "register_started",
    }:
        event_key = f"public:{request.event_name}:{payload['referral_code']}:{payload['anonymous_id']}"
    if event_key:
        event = add_growth_event_once(
            db, idempotency_key=event_key, id=str(uuid4()), user_id=None,
            event_metadata=payload.pop("metadata"), **payload,
        )
    else:
        event = GrowthEvent(id=str(uuid4()), user_id=None, event_metadata=payload.pop("metadata"), **payload)
        db.add(event)
    db.commit()
    return {"id": event.id, "event_name": event.event_name}


@router.post("/plans/{plan_id}/result-share")
def create_result_share(
    plan_id: str,
    request: Optional[CreateResultShareRequest] = None,
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
):
    plan = db.query(BettingPlan).filter(BettingPlan.id == plan_id).first()
    settlement = db.query(Settlement).filter(Settlement.plan_id == plan_id).first()
    if not plan or not settlement or plan.status != PlanStatus.COMPLETED:
        raise HTTPException(status_code=409, detail="只有已完成并结算的计划才能分享成果")
    if user_id not in (plan.creator_id, plan.participant_id):
        raise HTTPException(status_code=403, detail="您不是该计划的参与者")
    achieved = settlement.creator_achieved if user_id == plan.creator_id else settlement.participant_achieved
    if not achieved:
        raise HTTPException(status_code=409, detail="完成目标后才能分享成果")
    explicit_mode = request is not None and "display_mode" in request.model_fields_set
    display_mode = request.display_mode if request else "completion"
    share = db.query(AchievementShare).filter(
        AchievementShare.plan_id == plan_id,
        AchievementShare.user_id == user_id,
    ).first()
    if not share:
        share = AchievementShare(
            id=str(uuid4()), plan_id=plan_id, user_id=user_id,
            share_token=secrets.token_urlsafe(32),
            display_mode=display_mode,
        )
        db.add(share)
        add_growth_event_once(
            db, idempotency_key=f"achievement_shared:{plan_id}:{user_id}:{share.share_token}",
            id=str(uuid4()), user_id=user_id, event_name="achievement_shared",
            event_metadata={"plan_id": plan_id}, referral_code=share.share_token,
        )
        db.commit()
    elif not share.enabled or share.revoked_at is not None:
        # 撤销后重新分享必须轮换令牌，避免旧链接重新获得访问权，也不能把失效链接发给用户。
        share.share_token = secrets.token_urlsafe(32)
        share.enabled = True
        share.revoked_at = None
        share.display_mode = display_mode
        add_growth_event_once(
            db, idempotency_key=f"achievement_shared:{plan_id}:{user_id}:{share.share_token}",
            id=str(uuid4()), user_id=user_id, event_name="achievement_shared",
            event_metadata={"plan_id": plan_id, "re_shared": True}, referral_code=share.share_token,
        )
        db.commit()
    elif not explicit_mode and share.display_mode == "metric":
        # Keep historical permissions unchanged without returning a metric link by default.
        raise HTTPException(status_code=409, detail="此成果链接会展示减重数值，请明确选择要分享的内容。")
    elif explicit_mode and share.display_mode != display_mode:
        share.display_mode = display_mode
        db.commit()
    share_path = f"/api/growth/result-shares/{share.share_token}/landing"
    return {"share_token": share.share_token, "share_url": f"{settings.PUBLIC_API_URL.rstrip('/')}{share_path}"}


def _get_result_share(token: str, db: Session):
    share = db.query(AchievementShare).join(User, User.id == AchievementShare.user_id).filter(
        User.password_hash != DELETED_PASSWORD_HASH,
        AchievementShare.share_token == token,
        AchievementShare.enabled.is_(True),
        AchievementShare.revoked_at.is_(None),
    ).first()
    if not share:
        raise HTTPException(status_code=404, detail="成果分享不存在或已关闭")
    plan = db.query(BettingPlan).filter(BettingPlan.id == share.plan_id).first()
    settlement = db.query(Settlement).filter(Settlement.plan_id == share.plan_id).first()
    if not plan or not settlement:
        raise HTTPException(status_code=404, detail="成果分享不存在")
    return share, plan, settlement


def _support_count(token: str, db: Session) -> int:
    return db.query(func.count(GrowthEvent.id)).filter(
        GrowthEvent.event_name == "support_clicked",
        GrowthEvent.referral_code == token,
    ).scalar() or 0


@router.get("/result-shares/{token}")
def get_result_share(token: str, db: Session = Depends(get_db)):
    share, plan, settlement = _get_result_share(token, db)
    creator = share.user_id == plan.creator_id
    display_metric = share.display_mode == "metric"
    payload = {
        "status": "completed",
        "achieved": True,
        "weight_loss": (settlement.creator_weight_loss if creator else settlement.participant_weight_loss)
        if display_metric else None,
        "display_mode": share.display_mode,
        "completed_at": settlement.settlement_date,
        "duration_days": max(1, (plan.end_date - plan.start_date).days),
        "support_count": _support_count(token, db),
    }
    return JSONResponse(
        content=jsonable_encoder(payload),
        headers={"Cache-Control": "private, no-store, max-age=0", "X-Robots-Tag": "noindex, nofollow, noarchive"},
    )


@router.get("/result-shares/{token}/landing", response_class=HTMLResponse)
def get_result_share_landing(token: str, db: Session = Depends(get_db)):
    share, plan, settlement = _get_result_share(token, db)
    creator = share.user_id == plan.creator_id
    loss = settlement.creator_weight_loss if creator else settlement.participant_weight_loss
    display_metric = share.display_mode == "metric"
    support_count = _support_count(token, db)
    landing_url = f"{settings.PUBLIC_API_URL.rstrip('/')}/api/growth/result-shares/{token}/landing"
    image_url = f"{settings.PUBLIC_API_URL.rstrip('/')}/api/growth/result-shares/{token}/og-image.svg"
    duration_days = max(1, (plan.end_date - plan.start_date).days)
    result_text = f"减重 {loss:.1f} kg" if display_metric else "目标已完成"
    meta_description = (
        f"我完成了一次真实的减重承诺，减重 {loss:.1f} kg，周期 {duration_days} 天。"
        if display_metric else f"我完成了一次真实的减重承诺，周期 {duration_days} 天。"
    )
    og_description = (
        f"已完成减重 {loss:.1f} kg · 挑战周期 {duration_days} 天"
        if display_metric else f"目标已完成 · 挑战周期 {duration_days} 天"
    )
    cta_label = "我也想完成一个目标"
    html = f"""<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>
 <meta name='viewport' content='width=device-width,initial-scale=1'><meta name='robots' content='noindex,nofollow,noarchive'>
 <meta name='description' content='{meta_description}'>
<link rel='canonical' href='{landing_url}'><meta property='og:type' content='article'>
 <meta property='og:site_name' content='Weight Bet'><meta property='og:title' content='我完成了这场减重目标'>
 <meta property='og:description' content='{og_description}'>
<meta property='og:url' content='{landing_url}'><meta property='og:image' content='{image_url}'>
 <meta name='twitter:card' content='summary_large_image'><meta name='twitter:title' content='我完成了这场减重目标'>
 <meta name='twitter:description' content='{og_description}'>
<meta name='twitter:image' content='{image_url}'><title>我完成了这场减重目标｜Weight Bet</title></head>
<style>body{{margin:0;background:#f7f4ef;color:#24302b;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif}}main{{max-width:560px;margin:10vh auto;padding:32px 24px}}.card{{background:#fff;border-radius:24px;padding:30px;box-shadow:0 18px 50px #24302b18}}.eyebrow{{color:#c96f4a;letter-spacing:.12em;font-size:12px;font-weight:700}}h1{{font-size:32px;margin:12px 0}}p{{line-height:1.7;color:#66736d}}.result{{font-size:42px;font-weight:750;color:#c96f4a;margin:24px 0 4px}}.sub{{font-size:14px;color:#66736d}}.support-count{{margin-top:18px;padding:10px 12px;border-radius:12px;background:#f4f7f2;color:#39705d;font-size:13px}}.actions{{display:flex;gap:10px;margin-top:24px}}button,a{{flex:1;text-align:center;padding:14px;border-radius:14px;font:inherit;cursor:pointer}}button{{border:1px solid #d9dfda;background:#fff;color:#24302b}}a{{background:#24302b;color:#fff;text-decoration:none}}#support-status{{display:block;min-height:20px;margin-top:10px;color:#66736d;font-size:13px}}</style>
<main><section class='card'><div class='eyebrow'>WEIGHT BET / RESULT</div><h1>我完成了这场减重目标</h1><div class='result'>{result_text}</div><div class='sub'>已完成 · 结算已验证 · 挑战周期 {duration_days} 天</div><p>这张成果卡基于 Weight Bet 结算记录生成，记录的是一次真实完成的承诺。你也可以从一个适合自己的小目标开始。</p><p class='privacy'>提示：任何拿到此链接的人都可以查看这张成果卡；你可以随时在计划详情中关闭分享。</p><div class='support-count' id='support-count'>已有 {support_count} 人为这次完成加油</div><div class='actions'><button id='support' type='button'>👏 为他加油</button><button id='share-result' type='button'>↗ 分享成果</button><a id='create-goal' href='/api/growth/result-shares/{token}/cta'>{cta_label}</a></div><span id='support-status' aria-live='polite'></span></section></main><script>const anonymousId=sessionStorage.getItem('weight_bet_anonymous_id')||(crypto.randomUUID?crypto.randomUUID():'web-'+Date.now()+'-'+Math.random().toString(36).slice(2));sessionStorage.setItem('weight_bet_anonymous_id',anonymousId);const query=new URLSearchParams(window.location.search);const attributionSource=(query.get('utm_source')||'web_landing').slice(0,50);const attributionCampaign=(query.get('utm_campaign')||'').slice(0,100);const shareUrlObject=new URL(window.location.href);shareUrlObject.searchParams.set('utm_source','web_result_share');shareUrlObject.searchParams.set('utm_campaign','achievement_result');const shareUrl=shareUrlObject.toString();const trackPublicEvent=(eventName)=>fetch('/api/growth/public-events',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{event_name:eventName,referral_code:'{token}',anonymous_id:anonymousId,source:attributionSource,campaign:attributionCampaign||undefined}})}}).catch(()=>{{}});trackPublicEvent('landing_viewed');
document.getElementById('create-goal').addEventListener('click',function(event){{event.preventDefault();const targetUrl=new URL(this.href,window.location.href);if(attributionSource)targetUrl.searchParams.set('utm_source',attributionSource);if(attributionCampaign)targetUrl.searchParams.set('utm_campaign',attributionCampaign);trackPublicEvent('cta_clicked').finally(()=>{{window.location.href=targetUrl.toString();}});}});
 document.getElementById('share-result').addEventListener('click',async function(){{const button=this;button.disabled=true;try{{if(navigator.share){{await navigator.share({{title:'我完成了这场减重目标',text:'我完成了一次真实的减重承诺，来看看我的成果。',url:shareUrl}});await fetch('/api/growth/result-shares/{token}/share-clicked',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{anonymous_id:anonymousId,source:attributionSource}})}});document.getElementById('support-status').textContent='成果链接已准备好分享';}}else if(navigator.clipboard){{await navigator.clipboard.writeText(shareUrl);await fetch('/api/growth/result-shares/{token}/share-clicked',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{anonymous_id:anonymousId,source:attributionSource}})}});document.getElementById('support-status').textContent='成果链接已复制，可以发给朋友';}}else{{throw new Error();}}}}catch(error){{if(error.name!=='AbortError')document.getElementById('support-status').textContent='暂时无法分享，请复制浏览器地址';}}finally{{button.disabled=false;}}}});
document.getElementById('support').addEventListener('click',async function(){{const button=this;button.disabled=true;try{{const response=await fetch('/api/growth/result-shares/{token}/support',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{reaction:'clap',anonymous_id:anonymousId}})}});if(!response.ok)throw new Error();const payload=await response.json();document.getElementById('support-status').textContent='已送出鼓励';document.getElementById('support-count').textContent='已有 '+payload.support_count+' 人为这次完成加油';button.textContent='👏 已加油';}}catch(error){{button.disabled=false;document.getElementById('support-status').textContent='暂时无法送出，请稍后再试';}}}});</script></html>"""
    if not display_metric:
        html = html.replace(
            "提示：任何拿到此链接的人都可以查看这张成果卡；你可以随时在计划详情中关闭分享。",
            "提示：任何拿到此链接的人都可以查看这张成果卡；分享者可以选择只展示完成状态。",
        )
    return HTMLResponse(content=html, headers={
        "Cache-Control": "private, no-store, max-age=0",
        "X-Robots-Tag": "noindex, nofollow, noarchive",
    })


@router.post("/result-shares/{token}/support")
def support_result_share(token: str, request: SupportRequest, db: Session = Depends(get_db)):
    """允许观看者免注册发送一次轻量鼓励。"""
    share, plan, _ = _get_result_share(token, db)
    if request.anonymous_id and db.query(GrowthEvent.id).filter(
        GrowthEvent.event_name == "support_clicked",
        GrowthEvent.referral_code == token,
        GrowthEvent.anonymous_id == request.anonymous_id,
    ).first():
        return {"supported": True, "reaction": request.reaction, "already_recorded": True, "support_count": _support_count(token, db)}
    add_growth_event_once(
        db, idempotency_key=f"support:{token}:{request.anonymous_id}",
        id=str(uuid4()), event_name="support_clicked", referral_code=token,
        anonymous_id=request.anonymous_id,
        event_metadata={"plan_id": plan.id, "reaction": request.reaction},
    )
    db.commit()
    return {"supported": True, "reaction": request.reaction, "support_count": _support_count(token, db)}


@router.post("/result-shares/{token}/share-clicked")
def result_share_clicked(token: str, request: ShareClickRequest, db: Session = Depends(get_db)):
    """记录成果链接真正交给系统分享面板的动作，避免把生成链接误当成分享成功。"""
    share, plan, _ = _get_result_share(token, db)
    if request.anonymous_id and db.query(GrowthEvent.id).filter(
        GrowthEvent.event_name == "share_clicked",
        GrowthEvent.referral_code == token,
        GrowthEvent.anonymous_id == request.anonymous_id,
    ).first():
        return {"recorded": True, "already_recorded": True}
    add_growth_event_once(
        db, idempotency_key=f"share-click:{token}:{request.anonymous_id}",
        id=str(uuid4()), user_id=share.user_id, event_name="share_clicked",
        referral_code=token, anonymous_id=request.anonymous_id,
        source=request.source, event_metadata={"plan_id": plan.id},
    )
    db.commit()
    return {"recorded": True}


@router.get("/result-shares/{token}/og-image.svg", response_class=Response)
def get_result_share_og_image(token: str, db: Session = Depends(get_db)):
    """Return a privacy-safe preview image for social link unfurling."""
    share, plan, settlement = _get_result_share(token, db)
    creator = share.user_id == plan.creator_id
    loss = settlement.creator_weight_loss if creator else settlement.participant_weight_loss
    duration_days = max(1, (plan.end_date - plan.start_date).days)
    result_text = f"减重 {loss:.1f} kg" if share.display_mode == "metric" else "目标已完成"
    svg = f"""<svg xmlns='http://www.w3.org/2000/svg' width='1200' height='630' viewBox='0 0 1200 630'>
<rect width='1200' height='630' fill='#f7f4ef'/><rect x='72' y='64' width='1056' height='502' rx='36' fill='#ffffff'/>
<text x='132' y='156' fill='#c96f4a' font-family='Arial,sans-serif' font-size='26' font-weight='700' letter-spacing='5'>WEIGHT BET / RESULT</text>
<text x='132' y='260' fill='#24302b' font-family='Arial,sans-serif' font-size='56' font-weight='700'>我完成了这场减重目标</text>
 <text x='132' y='388' fill='#c96f4a' font-family='Arial,sans-serif' font-size='78' font-weight='700'>{result_text}</text>
<text x='132' y='454' fill='#66736d' font-family='Arial,sans-serif' font-size='28'>已完成 · 挑战周期 {duration_days} 天</text>
</svg>"""
    return Response(
        content=svg,
        media_type="image/svg+xml",
        headers={"Cache-Control": "private, no-store, max-age=0", "X-Robots-Tag": "noindex, nofollow, noarchive"},
    )


@router.get("/result-shares/{token}/cta")
def result_share_cta(
    token: str,
    utm_source: Optional[str] = Query(default=None, max_length=50),
    utm_campaign: Optional[str] = Query(default=None, max_length=100),
    db: Session = Depends(get_db),
):
    share, plan, _ = _get_result_share(token, db)
    params = {"ref": token}
    if utm_source:
        params["utm_source"] = utm_source
    if utm_campaign:
        params["utm_campaign"] = utm_campaign
    return RedirectResponse(
        url=f"{settings.PUBLIC_APP_URL.rstrip('/')}/register?{urlencode(params)}",
        status_code=307,
    )


@router.post("/result-shares/{token}/revoke")
def revoke_result_share(
    token: str,
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
):
    share, _, _ = _get_result_share(token, db)
    if share.user_id != user_id:
        raise HTTPException(status_code=403, detail="只有分享者可以撤销成果分享")
    share.enabled = False
    share.revoked_at = datetime.now(timezone.utc)
    db.commit()
    return {"revoked": True}


@router.post("/plans/{plan_id}/result-share/revoke")
def revoke_plan_result_share(
    plan_id: str,
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
):
    """Allow the owner to close the active achievement share from plan detail."""
    share = db.query(AchievementShare).filter(
        AchievementShare.plan_id == plan_id,
        AchievementShare.user_id == user_id,
        AchievementShare.enabled.is_(True),
        AchievementShare.revoked_at.is_(None),
    ).first()
    if not share:
        return {"revoked": False}
    share.enabled = False
    share.revoked_at = datetime.now(timezone.utc)
    db.commit()
    return {"revoked": True}
