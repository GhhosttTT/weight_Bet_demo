"""Run from backend with PG_BIN pointing to local PostgreSQL binaries and node >= 18."""
import os
import secrets
import select
import socket
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[1]


def run():
    # Never use an existing database, .env, signing key, email service or Redis.
    pg = Path(os.environ["PG_BIN"]).resolve()
    with tempfile.TemporaryDirectory(prefix="wb-join-", dir="/tmp") as tmp:
        db = Path(tmp) / "db"
        env = dict(PATH=os.environ["PATH"], HOME=tmp, PYTHONPATH=str(ROOT),
                   DATABASE_URL=f"postgresql+psycopg2://wb_fixture@/postgres?host={tmp}&port=57987",
                   SECRET_KEY=secrets.token_hex(32), REDIS_URL="redis://127.0.0.1:1/0",
                   PAYMENT_PROVIDER="demo", ENVIRONMENT="development", WEIGHT_BET_SKIP_DOTENV="1",
                   ALLOWED_HOSTS="127.0.0.1", ALLOWED_ORIGINS="https://fixture.invalid",
                   GOOGLE_CLIENT_IDS="fixture-not-real")

        def command(*args):
            subprocess.run(args, check=True, env=env, cwd=ROOT)

        command(pg / "initdb", "-D", db, "-U", "wb_fixture", "-A", "trust", "--no-locale", "-E", "UTF8")
        ctl = [pg / "pg_ctl", "-D", db, "-w"]
        command(*ctl, "-l", Path(tmp) / "pg.log", "-o",
                f"-k {tmp} -p 57987 -c listen_addresses='' -c timezone=Asia/Shanghai", "start")
        try:
            if sys.argv[1:] == ["--progress"]:
                env["FIXTURE_PASSWORD"] = secrets.token_hex(16)
                for stage in ("before", "after"):
                    if stage == "after":
                        command(*ctl, "-l", Path(tmp) / "pg.log", "-m", "fast", "restart")
                    command(sys.executable, "-c", "from scripts.check_join import exercise; "
                            f"from scripts.check_progress import {stage}; exercise({stage})")
            else:
                command(sys.executable, "-c", "from scripts.check_join import exercise; exercise()")
        finally:
            command(*ctl, "-m", "fast", "stop")


def exercise(check=None):
    import httpx
    import uvicorn
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import text
    from sqlalchemy.engine import make_url

    url = make_url(os.environ["DATABASE_URL"])
    assert url.host is None and Path(url.query["host"]).name.startswith("wb-join-")
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen()
    address = sock.getsockname()
    origin = f"http://127.0.0.1:{address[1]}"
    connect = socket.socket.connect

    def guarded(self, dest):
        if self.family == socket.AF_UNIX or dest == address:
            return connect(self, dest)
        raise OSError("fixture network disabled")

    socket.socket.connect = guarded
    command.upgrade(Config("alembic.ini"), "head")
    from app.main import app
    from app.config import settings
    from app.database import engine
    from app.redis_client import FakeRedis, get_redis
    from app.services.invitation_email_service import InvitationEmailService
    from app.services.notification_service import NotificationService

    assert settings.PAYMENT_PROVIDER == "demo" and isinstance(get_redis(), FakeRedis)
    settings.PUBLIC_APP_URL = settings.PUBLIC_API_URL = origin
    InvitationEmailService.deliver = staticmethod(lambda *args: ("pending_delivery", None))
    NotificationService.send_plan_invitation_notification = staticmethod(
        lambda *args, **kw: SimpleNamespace(success=True)
    )
    NotificationService.send_plan_invitation_accepted_notification = staticmethod(lambda *args: None)
    NotificationService.send_plan_confirmed_notification = staticmethod(lambda *args: None)
    NotificationService.send_plan_rejected_notification = staticmethod(lambda *args: None)
    server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="warning"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        for _ in range(200):
            if server.started:
                break
            time.sleep(.03)
        assert server.started
        with httpx.Client(base_url=origin, trust_env=False, timeout=10) as http:
            (check or scenarios)(http, engine, text, origin)
    finally:
        server.should_exit = True
        thread.join(10)
        sock.close()
        engine.dispose()


def scenarios(http, engine, text, origin):
    def sql(statement, **kw):
        with engine.begin() as db:
            result = db.execute(text(statement), kw)
            if result.returns_rows:
                return result.all()

    def post(path, body, user=None, expected=200):
        headers = {"Authorization": "Bearer " + user["access_token"]} if user else {}
        response = http.post(path, json=body, headers=headers)
        assert response.status_code == expected, (path, response.status_code)
        return response.json()

    def profile(name):
        return dict(email=name + "@example.com", password=secrets.token_hex(16), nickname=name,
                    age=32, gender="other", current_weight=79, height=171)

    def page(mode, **data):
        with subprocess.Popen(["node", "scripts/check_join.cjs"], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True, env={"PATH": os.environ["PATH"]}) as node:
            try:
                print(json.dumps(dict(origin=origin, mode=mode, **data)), file=node.stdin, flush=True)
                if mode == "register":
                    assert select.select([node.stdout], [], [], 10)[0]
                    assert node.stdout.readline().strip() == "shortfall"
                    # Simulate a separate wallet update only after the page showed the gap.
                    sql("UPDATE balances SET available_balance=9.50 WHERE user_id="
                        "(SELECT id FROM users WHERE email=:email)", email=data["profile"]["email"])
                    print("refresh", file=node.stdin, flush=True)
                assert node.wait(timeout=15) == 0
            finally:
                if node.poll() is None:
                    node.kill()

    now = datetime.now(timezone.utc)
    base = "/api/betting-plans"
    register = "/api/auth/register"
    creator, member, newbie = map(profile, ("creator", "member", "newbie"))
    a, b = [post(register, data, expected=201) for data in (creator, member)]
    sql("UPDATE balances SET available_balance=100")
    uid = b["user_id"]

    def invite(amount, who=member):
        return post(base, dict(initial_weight=80, target_weight=79, bet_amount=amount,
                               invitee_email=who["email"], start_date=(now-timedelta(days=1)).isoformat(),
                               end_date=(now+timedelta(days=12)).isoformat()), a, 201)

    def snapshot():
        return [sql("SELECT available_balance,frozen_balance FROM balances WHERE user_id=:u", u=uid),
                sql("SELECT id,participant_id,status FROM betting_plans ORDER BY id"),
                sql("SELECT id,status,responded_at FROM invitations ORDER BY id"),
                sql("SELECT id FROM transactions ORDER BY id"),
                sql("SELECT id FROM growth_events ORDER BY id")]

    first, second, fresh = invite(7.25), invite(13), invite(5.50, newbie)
    invitation_id, = sql("SELECT id FROM invitations WHERE plan_id=:p", p=first["id"])[0]
    receipt = f"/api/invitations/{invitation_id}/view"
    assert post(receipt, {}, b)["status"] == "viewed"
    token = first["invite_url"].split("/")[-1]
    post("/api/auth/handoff", {"invitation_token": token}, a, 409)
    code = post("/api/auth/handoff", {"invitation_token": token}, b)["handoff_url"].split("=")[-1]
    post("/api/auth/handoff/redeem", {"code": code.split(".")[0]}, expected=400)
    post("/api/auth/handoff/redeem", {"code": code})
    post("/api/auth/handoff/redeem", {"code": code}, expected=400)
    private = "/api/invitations/join-options?id=" + code.split(".")[1]
    assert http.get(private, headers={"Authorization": "Bearer " + a["access_token"]}).status_code == 404
    print("PASS wrong account, private preview, modified and reused handoffs", flush=True)

    generic = post("/api/auth/handoff", None, b)["handoff_url"]
    page("choose", url=generic)
    page("register", url=fresh["invite_url"], profile=newbie, plan=fresh["id"])
    assert sql("SELECT available_balance,frozen_balance FROM balances JOIN users ON users.id=user_id "
               "WHERE email=:email", email=newbie["email"]) == [(4, 5.50)]
    assert post(base + "/" + fresh["id"] + "/confirm", {}, a)["status"] == "active"
    print("PASS new member refresh after simulated balance change, exact freeze and confirmation", flush=True)
    page("login", url=first["invite_url"], profile=member, plan=first["id"])
    before = snapshot()
    post(receipt, {}, b, 409)
    assert before == snapshot()
    assert http.get(private, headers={"Authorization": "Bearer " + b["access_token"]}).status_code == 404
    print("PASS delayed read cannot reopen accepted invite or fall back to another plan", flush=True)
    assert tuple(map(float, snapshot()[0][0])) == (92.75, 7.25)
    post(base + "/" + first["id"] + "/confirm", {}, a)
    print("PASS real page scripts, choice, registration shortfall, viewed invite, login and confirm", flush=True)

    weights = {"initial_weight": 78, "target_weight": 77}
    path = base + "/" + second["id"] + "/accept"
    for table, column, key in [("invitations", "expires_at", "plan_id"), ("betting_plans", "end_date", "id")]:
        # A local time still ahead of the UTC wall clock must already count as expired.
        update = f"UPDATE {table} SET {column}=:deadline WHERE {key}=:p"
        sql(update, deadline=now-timedelta(seconds=2), p=second["id"])
        before = snapshot()
        expired = http.get(second["invite_url"])
        assert expired.status_code == 404 and "重新邀请" in expired.text
        assert "no-store" in expired.headers["cache-control"]
        post(path, weights, b, 409)
        assert before == snapshot()
        sql(update, deadline=now+timedelta(days=2), p=second["id"])
    print("PASS expiry in Asia/Shanghai and ended plan leave funds unchanged", flush=True)

    # Database failure after freeze has flushed, before the business transaction commits.
    sql("ALTER TABLE invitations ADD CONSTRAINT fixture_failure CHECK (status <> 'accepted') NOT VALID")
    before = snapshot()
    post(path, weights, b, 500)
    assert before == snapshot()
    sql("ALTER TABLE invitations DROP CONSTRAINT fixture_failure")
    print("PASS injected invitation write failure fully rolled back", flush=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        def accept(_):
            return http.post(path, json=weights, headers={"Authorization": "Bearer " + b["access_token"]}).status_code
        assert sorted(pool.map(accept, range(2))) == [200, 400]
    assert tuple(map(float, snapshot()[0][0])) == (79.75, 20.25)
    assert sql("SELECT count(*) FROM transactions WHERE user_id=:u", u=uid) == [(2,)]
    assert sql("SELECT count(*) FROM growth_events WHERE user_id=:u AND event_name='invite_accepted'", u=uid) == [(2,)]
    assert sql("SELECT count(*) FROM growth_events WHERE user_id=:u AND event_name='first_plan_joined'", u=uid) == [(1,)]
    print("PASS concurrent accepts, one freeze and event per plan, one activation", flush=True)


if __name__ == "__main__":
    run()
