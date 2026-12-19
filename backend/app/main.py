"""
FastAPI 应用主入口
"""
import html
import json
import secrets
from typing import Optional

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import SQLAlchemyError
from app.config import settings, validate_runtime_configuration
from app.logger import get_logger
from app.middleware.rate_limit import RateLimitMiddleware
from app.middleware.security import SecurityMiddleware
from app.middleware.error_handler import (
    http_exception_handler,
    validation_exception_handler,
    database_exception_handler,
    general_exception_handler
)
from pathlib import Path
from app.api import growth
from app.api import account_deletion
from app.i18n import SUPPORTED_LANGUAGES, resolve_language

logger = get_logger()

DEPLOYED_ENVIRONMENTS = {"production", "prod", "staging"}
EXPOSE_API_DOCS = settings.ENVIRONMENT.strip().lower() not in DEPLOYED_ENVIRONMENTS

# API 标签元数据
tags_metadata = [
    {
        "name": "认证",
        "description": "用户注册、登录、令牌刷新等认证相关操作",
    },
    {
        "name": "用户",
        "description": "用户个人信息管理、统计数据查询",
    },
    {
        "name": "支付",
        "description": "充值、提现、余额查询、交易历史",
    },
    {
        "name": "对赌计划",
        "description": "创建计划、邀请参与、接受/拒绝计划、查询计划详情",
    },
    {
        "name": "邀请",
        "description": "搜索好友、发送邀请、查看邀请列表、接受/拒绝邀请",
    },
    {
        "name": "打卡",
        "description": "每日打卡、上传照片、查看打卡历史、进度统计",
    },
    {
        "name": "结算",
        "description": "自动结算、查询结算详情、争议处理",
    },
    {
        "name": "结算选择",
        "description": "提交结算选择、查询选择状态、选择匹配",
    },
    {
        "name": "通知",
        "description": "推送通知、设备令牌注册",
    },
    {
        "name": "社交",
        "description": "排行榜、评论、鼓励、勋章系统、群组挑战",
    },
    {
        "name": "推荐",
        "description": "个性化健身和饮食推荐",
    },
]

# 创建 FastAPI 应用
app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="""
## 减肥对赌 APP API

基于对赌机制的减肥激励应用后端 API。

### 主要功能

* **用户认证**: 注册、登录、第三方登录
* **对赌计划**: 创建减肥计划、邀请好友、接受挑战
* **每日打卡**: 记录体重、上传照片、跟踪进度
* **自动结算**: 计划到期自动结算、资金分配
* **社交互动**: 排行榜、评论、勋章系统

### 认证方式

所有需要认证的 API 都需要在请求头中包含 JWT 令牌:

```
Authorization: Bearer <access_token>
```

### 错误响应格式

所有错误响应都遵循统一格式:

```json
{
  "detail": "错误描述信息"
}
```
    """,
    debug=settings.DEBUG,
    docs_url="/api/docs" if EXPOSE_API_DOCS else None,
    redoc_url="/api/redoc" if EXPOSE_API_DOCS else None,
    openapi_url="/api/openapi.json" if EXPOSE_API_DOCS else None,
    openapi_tags=tags_metadata,
    contact={
        "name": "API Support",
        "email": "support@weightloss-betting.com",
    },
    license_info={
        "name": "MIT",
    },
)

# 打卡图片使用随机文件名保存；读取必须经过带权限校验的打卡照片接口。
UPLOADS_DIR = Path(__file__).resolve().parents[1] / "uploads"
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

# 后台管理端是同一服务提供的轻量 Web 控制台，和移动端共用 API 与权限。
ADMIN_DIR = Path(__file__).resolve().parents[1] / "admin"
app.mount("/admin", StaticFiles(directory=str(ADMIN_DIR), html=True), name="admin")

# 注册全局错误处理器
app.add_exception_handler(HTTPException, http_exception_handler)
app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(SQLAlchemyError, database_exception_handler)
app.add_exception_handler(Exception, general_exception_handler)

# 配置 GZip 压缩中间件 (响应压缩)
app.add_middleware(GZipMiddleware, minimum_size=1000)

# 配置安全中间件 (最先执行)
app.add_middleware(SecurityMiddleware, enable_csrf=True)

# 配置限流中间件
app.add_middleware(RateLimitMiddleware, requests_per_minute=100)

# 配置 CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 配置受信任主机
if not settings.DEBUG:
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=settings.allowed_hosts_list
    )


@app.on_event("startup")
async def startup_event():
    """应用启动事件"""
    validate_runtime_configuration()
    logger.info("Starting {} v{}", settings.APP_NAME, settings.APP_VERSION)
    logger.info("Debug mode: {}", settings.DEBUG)


@app.on_event("shutdown")
async def shutdown_event():
    """应用关闭事件"""
    logger.info("Shutting down {}", settings.APP_NAME)


@app.get("/")
async def root():
    """根路径"""
    return {
        "name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "status": "running"
    }


@app.get("/health")
async def health_check():
    """健康检查"""
    return {"status": "healthy"}


@app.get("/api/config/locale", tags=["配置"])
async def locale_config(request: Request, lang: Optional[str] = Query(None, max_length=20)):
    """Negotiate presentation language; never use this result for business rules."""
    language, source, country = resolve_language(request, lang)
    response = JSONResponse({
        "language": language,
        "source": source,
        "country": country,
        "supported_languages": list(SUPPORTED_LANGUAGES),
    })
    response.headers["Content-Language"] = language
    response.headers["Vary"] = "Accept-Language, X-App-Language, CF-IPCountry, X-Country-Code"
    return response


@app.get("/register", response_class=HTMLResponse, include_in_schema=False)
async def web_register(
    ref: Optional[str] = Query(default=None, max_length=100),
    utm_source: Optional[str] = Query(default=None, max_length=50),
    utm_campaign: Optional[str] = Query(default=None, max_length=100),
    handoff: Optional[str] = Query(default=None, min_length=32, max_length=128),
):
    """Web fallback for achievement links when the mobile app is unavailable."""
    if handoff:
        handoff_value = html.escape(handoff, quote=True)
        return HTMLResponse(
            content=f"""<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><meta name='robots' content='noindex,nofollow,noarchive'><title>继续创建目标｜Weight Bet</title></head><body><p>正在打开创建目标页面…</p><script>location.replace('/create-plan?handoff={handoff_value}');</script></body></html>""",
            headers={"Cache-Control": "no-store, max-age=0"},
        )
    referral_value = html.escape(ref or "", quote=True)
    api_base = json.dumps(settings.PUBLIC_API_URL.rstrip("/"))
    source_value = json.dumps(utm_source or "web_register")
    campaign_value = json.dumps(utm_campaign or "")
    google_client_id = settings.GOOGLE_WEB_CLIENT_ID.strip()
    google_nonce = secrets.token_urlsafe(32) if google_client_id else ""
    google_client_id_value = html.escape(google_client_id, quote=True)
    google_nonce_value = html.escape(google_nonce, quote=True)
    google_login_markup = ""
    if google_client_id:
        google_login_markup = f"""<div class='divider'>或</div><div id='g_id_onload' data-client_id='{google_client_id_value}' data-callback='handleGoogleCredential' data-nonce='{google_nonce_value}' data-auto_prompt='false'></div><div class='g_id_signin' data-type='standard' data-size='large' data-theme='outline' data-text='continue_with' data-shape='rectangular' data-logo_alignment='left'></div>"""
    login_markup = f"""<details class='secondary'><summary>已有账号？登录后继续</summary><form id='login-form'><label>邮箱<input name='email' type='email' required autocomplete='email'></label><label>密码<input name='password' type='password' required autocomplete='current-password'></label><button id='login-submit' type='submit'>登录并继续</button><div id='login-status' aria-live='polite'></div></form><script>(function(){{const form=document.getElementById('login-form');const status=document.getElementById('login-status');const continueApp=document.getElementById('continue-app');const apiBase={json.dumps(settings.PUBLIC_API_URL.rstrip('/'))};form.addEventListener('submit',async event=>{{event.preventDefault();const button=document.getElementById('login-submit');button.disabled=true;status.textContent='正在登录…';const data=Object.fromEntries(new FormData(form).entries());try{{const response=await fetch(apiBase+'/api/auth/login',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(data)}});const payload=await response.json();if(!response.ok)throw new Error(payload.detail||'登录失败');const handoffResponse=await fetch(apiBase+'/api/auth/handoff',{{method:'POST',headers:{{'Authorization':'Bearer '+payload.access_token}}}});const handoff=await handoffResponse.json();if(!handoffResponse.ok)throw new Error('登录成功，但继续操作链接生成失败，请稍后重试');continueApp.href=handoff.handoff_url;continueApp.hidden=false;status.className='success';status.textContent='登录成功，点击上方按钮继续。';}}catch(error){{status.textContent=error.message||'登录失败，请检查邮箱和密码';button.disabled=false;}}}});}})();</script></details>"""
    return f"""<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>
<meta name='viewport' content='width=device-width,initial-scale=1'><title>创建你的第一个目标｜Weight Bet</title>
<style>body{{margin:0;background:#f7f4ef;color:#24302b;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif}}main{{max-width:560px;margin:6vh auto;padding:24px}}.card{{background:#fff;border-radius:28px;padding:32px;box-shadow:0 18px 50px #24302b18}}.eyebrow{{color:#c96f4a;letter-spacing:.12em;font-size:12px;font-weight:700}}h1{{font-size:32px;line-height:1.2;margin:12px 0}}p{{line-height:1.7;color:#66736d}}form{{display:grid;gap:14px;margin-top:24px}}label{{font-size:13px;color:#66736d}}input,select{{box-sizing:border-box;width:100%;padding:13px 14px;border:1px solid #d9dfda;border-radius:12px;font:inherit;background:#fff;color:#24302b}}button{{border:0;border-radius:14px;padding:15px;background:#24302b;color:#fff;font:inherit;font-weight:700;cursor:pointer}}button:disabled{{opacity:.6}}#status,#login-status{{min-height:24px;font-size:14px;color:#66736d}}#continue-app{{display:block;margin-top:12px;padding:13px;border-radius:14px;background:#c96f4a;color:#fff;text-align:center;text-decoration:none;font-weight:700}}.secondary{{margin-top:20px;padding-top:20px;border-top:1px solid #e2e6e3}}.secondary summary{{cursor:pointer;color:#39705d;font-weight:700}}.divider{{display:flex;align-items:center;gap:12px;margin:18px 0;color:#9aa49f;font-size:13px}}.divider:before,.divider:after{{content:'';height:1px;flex:1;background:#e2e6e3}}.success{{color:#39755b!important}}</style></head>
<body><main><section class='card'><div class='eyebrow'>WEIGHT BET / START SMALL</div><h1>从一个适合自己的目标开始</h1><p>成果分享来自一次已完成的真实承诺。你可以先创建账号，之后用同一账号打开移动端继续。</p>
<form id='register-form'><input type='hidden' name='referral_code' value='{referral_value}'><label>昵称<input name='nickname' required minlength='2' maxlength='50' autocomplete='nickname'></label><label>邮箱<input name='email' type='email' required autocomplete='email'></label><label>密码<input name='password' type='password' required minlength='8' autocomplete='new-password'></label><label>性别<select name='gender'><option value='other'>其他</option><option value='male'>男</option><option value='female'>女</option></select></label><label>年龄<input name='age' type='number' min='13' max='120' value='25' required></label><label>身高（cm）<input name='height' type='number' min='100' max='250' step='0.1' value='170' required></label><label>当前体重（kg）<input name='current_weight' type='number' min='30' max='300' step='0.1' value='70' required></label><button id='submit' type='submit'>创建账号</button><div id='status' aria-live='polite'></div><a id='continue-app' hidden>打开移动端继续创建目标</a></form>{login_markup}{google_login_markup}</section></main>
<script>const apiBase={api_base};const referralCode={json.dumps(ref or "")};const attributionSource={source_value};const attributionCampaign={campaign_value};const form=document.getElementById('register-form');const status=document.getElementById('status');const continueApp=document.getElementById('continue-app');const anonymousId=sessionStorage.getItem('weight_bet_anonymous_id')||(crypto.randomUUID?crypto.randomUUID():'web-'+Date.now()+'-'+Math.random().toString(36).slice(2));sessionStorage.setItem('weight_bet_anonymous_id',anonymousId);if(referralCode)fetch(apiBase+'/api/growth/public-events',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{event_name:'register_started',referral_code:referralCode,anonymous_id:anonymousId,source:attributionSource,campaign:attributionCampaign||undefined}})}}).catch(()=>{{}});const finishAuth=async(payload)=>{{const handoffResponse=await fetch(apiBase+'/api/auth/handoff',{{method:'POST',headers:{{'Authorization':'Bearer '+payload.access_token}}}});const handoff=await handoffResponse.json();if(!handoffResponse.ok)throw new Error('账号已创建，但移动端交接链接生成失败，请使用同一邮箱登录');continueApp.href=handoff.handoff_url;continueApp.hidden=false;status.className='success';status.textContent='账号已准备好，点击下方按钮继续创建目标。';}};form.addEventListener('submit',async(event)=>{{event.preventDefault();const button=document.getElementById('submit');button.disabled=true;status.textContent='正在创建账号…';const data=Object.fromEntries(new FormData(form).entries());data.age=Number(data.age);data.height=Number(data.height);data.current_weight=Number(data.current_weight);data.growth_source=attributionSource;data.growth_campaign=attributionCampaign||undefined;if(!data.referral_code)delete data.referral_code;try{{const response=await fetch(apiBase+'/api/auth/register',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(data)}});const payload=await response.json();if(!response.ok)throw new Error(payload.detail||'注册失败');await finishAuth(payload);form.reset();}}catch(error){{status.textContent=error.message||'暂时无法注册，请稍后再试';button.disabled=false;}}}});window.handleGoogleCredential=async(response)=>{{status.textContent='正在使用 Google 登录…';try{{const result=await fetch(apiBase+'/api/auth/google',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{id_token:response.credential,nonce:{json.dumps(google_nonce)},referral_code:referralCode||undefined,growth_source:attributionSource,growth_campaign:attributionCampaign||undefined}})}});const payload=await result.json();if(!result.ok)throw new Error(payload.detail||'Google 登录失败');await finishAuth(payload);}}catch(error){{status.textContent=error.message||'Google 登录失败，请稍后重试';}}}};</script>{"<script src='https://accounts.google.com/gsi/client' async defer></script>" if google_client_id else ""}</body></html>"""


@app.get("/accept-invite", response_class=HTMLResponse, include_in_schema=False)
async def web_accept_invite(
    handoff: str = Query(..., min_length=32, max_length=128),
):
    """Browser fallback for a newly registered user with a pending invitation."""
    handoff_value = json.dumps(handoff)
    api_base = json.dumps(settings.PUBLIC_API_URL.rstrip("/"))
    return HTMLResponse(content=f"""<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><meta name='robots' content='noindex,nofollow,noarchive'><title>接受好友目标｜Weight Bet</title><style>body{{margin:0;background:#f7f4ef;color:#24302b;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif}}main{{max-width:560px;margin:8vh auto;padding:24px}}.card{{background:#fff;border-radius:28px;padding:32px;box-shadow:0 18px 50px #24302b18}}label{{display:block;margin:14px 0 6px;color:#66736d;font-size:13px}}input{{box-sizing:border-box;width:100%;padding:13px;border:1px solid #d9dfda;border-radius:12px;font:inherit}}button{{width:100%;margin-top:18px;border:0;border-radius:14px;padding:15px;background:#24302b;color:#fff;font:inherit;font-weight:700}}#status,#invite-status{{min-height:24px;color:#66736d;line-height:1.6}}.success{{color:#39755b!important}}</style></head><body><main><section class='card'><div style='color:#c96f4a;letter-spacing:.12em;font-size:12px;font-weight:700'>WEIGHT BET / INVITATION</div><h1>接受好友的目标</h1><p id='summary'>正在读取邀请…</p><form id='accept-form' hidden><label>你的当前体重（kg）<input name='initial_weight' type='number' min='30' max='300' step='0.1' required></label><label>你的目标体重（kg）<input name='target_weight' type='number' min='30' max='300' step='0.1' required></label><button type='submit'>接受这个目标</button></form><div id='status' aria-live='polite'></div></section></main><script>const apiBase={api_base};const code={handoff_value};const summary=document.getElementById('summary');const status=document.getElementById('status');const form=document.getElementById('accept-form');let token=null;let invitation=null;(async()=>{{try{{const redeemed=await fetch(apiBase+'/api/auth/handoff/redeem',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{code}})}});const auth=await redeemed.json();if(!redeemed.ok)throw new Error(auth.detail||'交接链接已失效，请重新登录');token=auth.access_token;const response=await fetch(apiBase+'/api/invitations?status=pending',{{headers:{{'Authorization':'Bearer '+token}}}});const payload=await response.json();if(!response.ok)throw new Error(payload.detail||'邀请读取失败');invitation=(payload.invitations||[])[0];if(!invitation)throw new Error('邀请已处理或已过期');summary.textContent='来自 '+(invitation.inviter_name||'好友')+' 的邀请，目标金额 '+Number(invitation.bet_amount||0).toFixed(2)+' 元，周期 '+(invitation.duration_days||0)+' 天。接受前请确认你愿意承担对应金额。';form.hidden=false;}}catch(error){{status.textContent=error.message;}}}})();form.addEventListener('submit',async event=>{{event.preventDefault();const button=form.querySelector('button');button.disabled=true;status.textContent='正在接受邀请…';const data=Object.fromEntries(new FormData(form).entries());data.initial_weight=Number(data.initial_weight);data.target_weight=Number(data.target_weight);try{{const response=await fetch(apiBase+'/api/betting-plans/'+encodeURIComponent(invitation.plan_id)+'/accept',{{method:'POST',headers:{{'Content-Type':'application/json','Authorization':'Bearer '+token}},body:JSON.stringify(data)}});const payload=await response.json();if(!response.ok)throw new Error(payload.detail||'接受邀请失败');form.hidden=true;summary.textContent='你已接受 '+(invitation.inviter_name||'好友')+' 的邀请。';status.className='success';status.textContent='邀请已接受，等待创建者确认后，计划会正式开始。';}}catch(error){{status.textContent=error.message;button.disabled=false;}}}});</script></body></html>""", headers={"Cache-Control": "private, no-store, max-age=0", "X-Robots-Tag": "noindex, nofollow, noarchive"})


@app.get("/create-plan", response_class=HTMLResponse, include_in_schema=False)
async def web_create_plan(
    handoff: str = Query(..., min_length=32, max_length=128),
):
    """Allow a browser fallback to finish the first-plan action after app handoff."""
    handoff_value = json.dumps(handoff)
    api_base = json.dumps(settings.PUBLIC_API_URL.rstrip("/"))
    return HTMLResponse(content=f"""<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><meta name='robots' content='noindex,nofollow,noarchive'><title>创建你的第一个目标｜Weight Bet</title><style>body{{margin:0;background:#f7f4ef;color:#24302b;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif}}main{{max-width:560px;margin:6vh auto;padding:24px}}.card{{background:#fff;border-radius:28px;padding:32px;box-shadow:0 18px 50px #24302b18}}h1{{font-size:32px;line-height:1.2;margin:12px 0}}p{{line-height:1.7;color:#66736d}}form{{display:grid;gap:14px;margin-top:24px}}label{{font-size:13px;color:#66736d}}input{{box-sizing:border-box;width:100%;padding:13px 14px;border:1px solid #d9dfda;border-radius:12px;font:inherit;background:#fff;color:#24302b}}button{{border:0;border-radius:14px;padding:15px;background:#24302b;color:#fff;font:inherit;font-weight:700;cursor:pointer}}button:disabled{{opacity:.6}}#status{{min-height:24px;font-size:14px;color:#66736d}}.success{{color:#39755b!important}}.next{{display:grid;gap:12px;margin-top:20px;padding-top:20px;border-top:1px solid #e5e9e5}}</style></head><body><main><section class='card'><div style='color:#c96f4a;letter-spacing:.12em;font-size:12px;font-weight:700'>WEIGHT BET / START SMALL</div><h1>把完成感延续成下一个目标</h1><p>账号已准备好。设置一个 30 天左右、自己愿意坚持的目标。</p><form id='plan-form' hidden><label>赌金（元）<input name='bet_amount' type='number' min='0.01' step='0.01' value='10' required></label><label>开始日期<input name='start_date' type='date' required></label><label>结束日期<input name='end_date' type='date' required></label><label>当前体重（kg）<input name='initial_weight' type='number' min='30' max='300' step='0.1' required></label><label>目标体重（kg）<input name='target_weight' type='number' min='30' max='300' step='0.1' required></label><label>好友邮箱<input name='invitee_email' type='email' required placeholder='friend@example.com'></label><label>给自己的备注<input name='description' maxlength='500' placeholder='例如：每天走路 8000 步'></label><button id='submit' type='submit'>创建我的目标</button></form><div id='status' aria-live='polite'>正在安全恢复账号…</div><div id='next-actions' class='next' hidden><p>目标还需要一位参与者才能激活。邀请一个愿意和你一起完成的人，承诺才会真正开始。</p><form id='invite-form'><label>好友邮箱<input name='invitee_email' type='email' required placeholder='friend@example.com'></label><button type='submit'>邀请好友参与</button></form><div id='invite-status' aria-live='polite'></div></div></section></main><script>const apiBase={api_base};const code={handoff_value};const form=document.getElementById('plan-form');const status=document.getElementById('status');const nextActions=document.getElementById('next-actions');const inviteForm=document.getElementById('invite-form');const inviteStatus=document.getElementById('invite-status');let accessToken=null;let createdPlanId=null;const toDate=offset=>{{const date=new Date(Date.now()+offset*86400000);return date.toISOString().slice(0,10)}};document.querySelector('[name=start_date]').value=toDate(1);document.querySelector('[name=end_date]').value=toDate(31);(async()=>{{try{{const response=await fetch(apiBase+'/api/auth/handoff/redeem',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{code}})}});const payload=await response.json();if(!response.ok)throw new Error(payload.detail||'交接链接已失效，请重新登录');accessToken=payload.access_token;form.hidden=false;status.textContent='账号已恢复，请设置你的第一个目标。';}}catch(error){{status.textContent=error.message;}}}})();form.addEventListener('submit',async event=>{{event.preventDefault();const button=document.getElementById('submit');button.disabled=true;status.textContent='正在创建目标…';const data=Object.fromEntries(new FormData(form).entries());data.bet_amount=Number(data.bet_amount);data.initial_weight=Number(data.initial_weight);data.target_weight=Number(data.target_weight);data.invitee_email=document.querySelector('[name=invitee_email]').value.trim();data.start_date=data.start_date+'T00:00:00Z';data.end_date=data.end_date+'T00:00:00Z';try{{const response=await fetch(apiBase+'/api/betting-plans',{{method:'POST',headers:{{'Content-Type':'application/json','Authorization':'Bearer '+accessToken}},body:JSON.stringify(data)}});const payload=await response.json();if(!response.ok)throw new Error(payload.detail||'创建目标失败');createdPlanId=payload.id;form.hidden=true;nextActions.hidden=!payload.invite_url;inviteForm.hidden=true;if(payload.invite_url&&navigator.clipboard){{await navigator.clipboard.writeText(payload.invite_url).catch(()=>{{}});}}inviteStatus.textContent=payload.invite_url?'邀请链接：'+payload.invite_url:'';status.className='success';status.textContent=payload.invite_url?'目标已创建，邀请链接已复制或显示在下方，可发送给好友。':'目标已创建，等待好友接受后，计划会进入激活流程。';}}catch(error){{status.textContent=error.message;button.disabled=false;}}}});inviteForm.addEventListener('submit',async event=>{{event.preventDefault();const button=inviteForm.querySelector('button');button.disabled=true;inviteStatus.textContent='正在发送邀请…';const data=Object.fromEntries(new FormData(inviteForm).entries());try{{const response=await fetch(apiBase+'/api/betting-plans/'+encodeURIComponent(createdPlanId)+'/invite',{{method:'POST',headers:{{'Content-Type':'application/json','Authorization':'Bearer '+accessToken}},body:JSON.stringify(data)}});const payload=await response.json();if(!response.ok)throw new Error(payload.detail||'邀请失败');inviteStatus.className='success';inviteStatus.textContent='邀请已发送。等待好友接受后，计划会进入激活流程。';button.disabled=true;}}catch(error){{inviteStatus.textContent=error.message;button.disabled=false;}}}});</script></body></html>""", headers={"Cache-Control": "private, no-store, max-age=0", "X-Robots-Tag": "noindex, nofollow, noarchive"})


@app.get("/.well-known/assetlinks.json", include_in_schema=False)
async def android_asset_links():
    """Android App Links association for the public app domain.

    The reverse proxy must expose this API route from PUBLIC_APP_URL. The
    fingerprint comes from the release signing certificate, never a debug key.
    """
    return JSONResponse([
        {
            "relation": ["delegate_permission/common.handle_all_urls"],
            "target": {
                "namespace": "android_app",
                "package_name": settings.ANDROID_APPLICATION_ID,
                "sha256_cert_fingerprints": [
                    settings.ANDROID_APP_LINK_SHA256_CERT_FINGERPRINT
                ],
            },
        }
    ])


@app.get("/apple-app-site-association", include_in_schema=False)
@app.get("/.well-known/apple-app-site-association", include_in_schema=False)
async def apple_app_site_association():
    """Universal Links association for the public app domain."""
    return JSONResponse({
        "applinks": {
            "details": [
                {
                    "appIDs": [
                        f"{settings.IOS_APPLE_TEAM_ID}.{settings.IOS_BUNDLE_ID}"
                    ],
                    "components": [
                        {"/": "/register*"}
                    ],
                }
            ]
        }
    })


# 导入路由
from app.api import auth, users, payments, betting_plans, check_ins, settlements, settlement_choices, notifications, social, invitations, pending_actions, recommendations, admin
app.include_router(account_deletion.router)
app.include_router(auth.router, prefix="/api/auth", tags=["认证"])
app.include_router(users.router, prefix="/api/users", tags=["用户"])
app.include_router(payments.router, prefix="/api/payments", tags=["支付"])
app.include_router(betting_plans.router, prefix="/api/betting-plans", tags=["对赌计划"])
app.include_router(invitations.router, prefix="/api", tags=["邀请"])
app.include_router(check_ins.router, prefix="/api", tags=["打卡"])
app.include_router(settlements.router, prefix="/api", tags=["结算"])
app.include_router(settlement_choices.router, prefix="/api", tags=["结算选择"])
app.include_router(notifications.router, prefix="/api", tags=["通知"])
app.include_router(social.router, prefix="/api/social", tags=["社交"])
app.include_router(pending_actions.router, prefix="/api", tags=["邀请"])
app.include_router(recommendations.router, prefix="/api/recommendations", tags=["推荐"])
app.include_router(growth.router, prefix="/api/growth", tags=["增长"])
app.include_router(admin.router, prefix="/api/admin", tags=["后台管理"])
