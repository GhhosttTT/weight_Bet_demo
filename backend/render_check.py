"""Ephemeral Render integration check. Run from the backend directory."""
import os
from pathlib import Path
import json
import re
import secrets
import tempfile

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.testclient import TestClient
from sqlalchemy import text
import uvicorn


def check_accounts(api):
    credentials = {"email": "integration@example.com", "password": secrets.token_hex(20)}
    with TestClient(api) as client:
        response = client.post("/api/auth/register", json={
            **credentials, "nickname": "Integration", "gender": "female",
            "age": 32, "height": 168, "current_weight": 70,
        })
        response.raise_for_status()
        uid = response.json()["user_id"]
        login = client.post("/api/auth/login", json=credentials)
        login.raise_for_status()
        refresh = client.post("/api/auth/refresh", json={"refresh_token": login.json()["refresh_token"]})
        refresh.raise_for_status()
        auth = {"Authorization": "Bearer " + refresh.json()["access_token"]}
        profile = client.get("/api/users/" + uid, headers=auth)
        profile.raise_for_status()
        if profile.json()["email"] != credentials["email"]:
            raise RuntimeError("Profile round trip failed")


def preview(directory):
    if Path(".env").exists():
        raise RuntimeError("Start the check in a clean backend checkout without a .env file")
    access = os.environ.get("PREVIEW_ACCESS_KEY", "").encode()
    if len(access) < 32:
        raise RuntimeError("PREVIEW_ACCESS_KEY is missing or too short")
    # Never let the smoke test write to an existing service or use live keys.
    os.environ.update(
        DATABASE_URL="sqlite:///" + str(Path(directory) / "check.db"),
        REDIS_URL="redis://127.0.0.1:1/0", SECRET_KEY=secrets.token_hex(32),
        DEBUG="false", ENVIRONMENT="test", ALLOW_LEGACY_ACCESS_TOKENS="false",
        PAYMENT_PROVIDER="demo", STRIPE_SECRET_KEY="", STRIPE_WEBHOOK_SECRET="",
        INVITATION_SMTP_HOST="", FCM_PROJECT_ID="", LOG_LEVEL="WARNING", ALLOWED_HOSTS="testserver,127.0.0.1,localhost," +
        os.environ.get("RENDER_EXTERNAL_HOSTNAME", ""),
    )
    config = Config("alembic.ini")
    target = ScriptDirectory.from_config(config).get_current_head()
    command.upgrade(config, "head")
    from app.database import engine
    from app.main import app as api, health_check

    from app import check_in_photos
    from app.database import SessionLocal
    from app.models.user import User
    from demo_seed import exercise
    check_in_photos.UPLOAD_ROOT = Path(directory) / "photos"
    check_accounts(api)
    with TestClient(api) as client:
        exercise(client, secrets.token_hex(20))
    # Only salted verifiers for high-entropy synthetic accounts are distributed.
    verifiers = json.loads(Path("preview_verifiers.json").read_text())
    with SessionLocal() as db:
        for name in ("alice@example.com", "bob@example.com"):
            db.query(User).filter_by(email=name).one().password_hash = verifiers[name]
        db.commit()
    server = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @server.get("/health")
    async def ready():
        with engine.connect() as db:
            revision = db.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            if revision != target:
                raise RuntimeError("Unexpected database revision")
            db.execute(text("SELECT id FROM users LIMIT 1")).scalar_one()
        return {**await health_check(), "service": "weight-bet-check",
                "startup_checks": ["register", "login", "refresh", "profile"],
                "preview": "two-player-v1", "settlement_cases": 4, "payments": "off", "storage": "temporary"}

    @server.get("/", response_class=HTMLResponse)
    async def home():
        await ready()
        return """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
        <meta name="viewport" content="width=device-width,initial-scale=1">
        <title>Weight Bet · 连接测试</title>
        <style>body{font:17px/1.75 system-ui;color:#15372e;background:#f4f8f5;
        margin:14vh auto;max-width:34em;padding:0 24px}h1{line-height:1.3}
        b,a{color:#006342}p{margin:1.5em 0}</style>
        <main><b>Weight Bet · 测试环境</b><h1>双人挑战内测已就绪</h1>
        <p>仅限受邀的两个测试账号。登录后打开「计划」，查看四种结算案例，或进入进行中的挑战提交模拟打卡。</p>
        <p>请勿使用真实身体数据。服务重启后恢复初始数据，注册、上传照片、充值和提现均已关闭。</p>
        <a href="/health">查看实时健康检查</a></main></html>"""

    async def dispatch(scope, receive, send):
        if scope["type"] != "http":
            return await server(scope, receive, send)
        request = Request(scope)
        path = scope["path"]
        # Exact method/path allowlist. The inner API validates bearer tokens and ownership.
        uid = r"[0-9a-f-]{36}"
        read = (
            r"/api/(config/locale|me/pending-actions|invitations|"
            rf"users/search|users/{uid}|payments/users/{uid}/(balance|transactions)|"
            rf"betting-plans/({uid}|users/{uid}/(plans|statistics))|"
            rf"check-ins/plan/{uid}/(progress|user/{uid})|settlement-choices/{uid}/status)"
        )
        write = (
            r"/api/(auth/(login|refresh|logout)|check-ins|betting-plans|"
            rf"betting-plans/{uid}/(accept|reject|cancel|confirm|revoke)|settlement-choices/{uid})"
        )
        if ((request.method == "GET" and re.fullmatch(read, path)) or
                (request.method == "POST" and re.fullmatch(write, path))):
            return await api(scope, receive, send)
        # Preserve existing key-gated health-check automation.
        allowed = (
            request.method == "POST" and path in {"/api/auth/register", "/api/auth/login", "/api/auth/refresh"}
            or request.method == "GET" and re.fullmatch(r"/api/users/[a-f0-9-]{36}", path)
        )
        key = request.headers.get("x-preview-key", "").encode()
        if allowed and secrets.compare_digest(key, access):
            scope = {**scope, "headers": [(k, v) for k, v in scope["headers"] if k.lower() != b"x-preview-key"]}
            return await api(scope, receive, send)
        return await server(scope, receive, send)

    return dispatch


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="weightbet-") as temp:
        host = "0.0.0.0" if os.getenv("RENDER") == "true" else "127.0.0.1"
        uvicorn.run(preview(temp), host=host, port=int(os.getenv("PORT", "8000")),
                    access_log=False, ws="none")
