"""Loopback-only progress scenarios invoked by scripts/check_join.py --progress."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import os
import subprocess
from threading import Barrier


BASE = "/api/betting-plans"
USERS = ["owner", "guest", "outsider"]


def profile(name):
    return dict(email=name+"@example.com", password=os.environ["FIXTURE_PASSWORD"])


def auth(user):
    return {"Authorization": "Bearer " + user["access_token"]}


def read(http, user, pid, expected=200):
    response = http.get(BASE+"/me/progress", params={"plan": pid}, headers=auth(user))
    assert response.status_code == expected, (response.status_code, expected)
    if expected == 200:
        assert "no-store" in response.headers["cache-control"]
        assert response.json()["demo"]
        item, = response.json()["plans"]
        assert item["id"] == pid and not any("email" in key or "weight" in key for key in item)
        return item


def before(http, engine, text, origin):
    def sql(statement, **kw):
        with engine.begin() as db:
            result = db.execute(text(statement), kw)
            if result.returns_rows:
                return result.all()

    def post(user, route, body=None, expected=200):
        response = http.post(route, headers=auth(user) if user else {}, json=body)
        assert response.status_code == expected, (route, response.status_code, expected)
        return response.json()

    def page(mode, pid, name, url=None):
        args = dict(origin=origin, mode=mode, plan=pid, profile=profile(name), url=url)
        subprocess.run(["node", "scripts/check_join.cjs"], input=json.dumps(args)+"\n", text=True,
                       timeout=20, check=True, env={"PATH":os.environ["PATH"]})

    a, b, c = [post(None, "/api/auth/register", dict(**profile(name), nickname=name, height=170,
               gender="other", current_weight=80, age=32), 201) for name in USERS]
    sql("UPDATE balances SET available_balance=100")
    now = datetime.now(timezone.utc)
    weights = dict(initial_weight=79, target_weight=78)

    def create(join=True):
        plan = post(a, BASE, dict(**weights, bet_amount=7.25, invitee_email=b["email"],
                    start_date=(now-timedelta(days=2)).isoformat(),
                    end_date=(now+timedelta(days=8)).isoformat()), 201)
        if join:
            post(b, BASE+"/"+plan["id"]+"/accept", weights)
            return plan["id"]
        return plan

    def snapshot():
        return [sql("SELECT user_id,available_balance,frozen_balance FROM balances ORDER BY user_id"),
                sql("SELECT id,participant_id,status FROM betting_plans ORDER BY id"),
                sql("SELECT id,status FROM invitations ORDER BY id"),
                sql("SELECT id FROM transactions ORDER BY id")]

    def released(pid, state):
        for u in [a,b]:
            item = read(http, u, pid)
            assert (item["status"], item["funds"], item["actions"]) == (state, "released", [])
        assert sql("SELECT type::text,count(*),sum(amount) FROM transactions WHERE related_plan_id=:p "
                   "GROUP BY type ORDER BY type::text", p=pid) == [("FREEZE",2,14.5),("UNFREEZE",2,14.5)]

    plan = create(False)
    pid = plan["id"]
    assert read(http,b,pid)["funds"] == "not_joined"
    page("lost-accept", pid, "guest", plan["invite_url"])
    assert read(http,a,pid)["actions"] == ["confirm","cancel"]
    assert read(http,b,pid)["actions"] == ["reject"]
    assert read(http,b,pid)["goal_kg"] is None
    assert read(http,a,pid)["goal_kg"] == 1
    original = snapshot()
    read(http,c,pid,404)
    for user, action in [(c,"reject"),(c,"cancel"),(b,"confirm"),(b,"cancel"),(c,"confirm")]:
        post(user,BASE+"/"+pid+"/"+action,expected=403)
    assert snapshot() == original
    print("PASS lost acceptance response recovered exact waiting plan, three-account access", flush=True)
    page("lost-doublecheck",pid,"owner")
    released(pid,"cancelled")
    details = http.get(BASE+"/"+pid, headers=auth(a)).json()
    assert details["participant_initial_weight"] is None and details["participant_target_weight"] is None
    assert sql("SELECT participant_initial_weight FROM betting_plans WHERE id=:p",p=pid) == [(79,)]
    assert sql("SELECT status FROM invitations WHERE plan_id=:p",p=pid) == [("expired",)]
    post(a,BASE+"/"+pid+"/cancel",expected=400)
    post(a,BASE+"/"+pid+"/doublecheck",{"action":"cancel"},409)
    released(pid,"cancelled")
    pid = create()
    page("lost-reject",pid,"guest")
    released(pid,"rejected")
    print("PASS lost creator cancellation and participant exit responses, refresh without replay", flush=True)

    pid = create()
    sql("UPDATE betting_plans SET end_date=:end WHERE id=:p", end=now-timedelta(seconds=2),p=pid)
    assert read(http,a,pid)["actions"] == ["cancel"]
    post(a,BASE+"/"+pid+"/confirm",expected=409)
    post(a,BASE+"/"+pid+"/cancel")
    released(pid,"cancelled")
    print("PASS past end cannot activate, existing cancellation remains available", flush=True)

    for action, actor in [("cancel",a),("reject",b),("abandon",a)]:
        pid = create()
        original = snapshot()
        # Block only the second release, after the first one has flushed.
        sql("ALTER TABLE transactions ADD CONSTRAINT block_second CHECK "
            f"(type <> 'UNFREEZE' OR user_id <> '{b['user_id']}') NOT VALID")
        post(actor,BASE+"/"+pid+"/"+action,{"confirmation":True},500)
        assert snapshot() == original
        sql("ALTER TABLE transactions DROP CONSTRAINT block_second")
        post(actor,BASE+"/"+pid+"/"+action,{"confirmation":True})
        released(pid,"rejected" if action == "reject" else "cancelled")
    assert all(row[1:] == (100,0) for row in snapshot()[0])
    print("PASS second release failure rolled back cancel, reject and pre-activation abandon",flush=True)

    handoff = post(a,"/api/auth/handoff")["handoff_url"].split("?")[1]
    page("lost-create", None, "owner", "/create-plan?"+handoff)
    (pid,), = sql("SELECT id FROM betting_plans WHERE status='PENDING'")
    print("PASS lost create response blocked duplicate submission, no unrelated plan preselected",flush=True)
    post(a, BASE+"/"+pid+"/revoke")
    pending = http.get("/api/me/pending-actions",headers=auth(b)).json()
    assert pid not in str(pending["invitations"])
    post(b, BASE+"/"+pid+"/reject",expected=403)
    assert read(http,a,pid)["funds"] == "released"
    print("PASS revoked invitation removed from pending actions, late reject blocked",flush=True)

    for pair in [((a,"cancel"),(b,"reject")), ((a,"confirm"),(b,"reject"))]:
        pid = create()
        barrier = Barrier(2)

        def decide(entry):
            user, action = entry
            barrier.wait(timeout=4)
            return http.post(BASE+"/"+pid+"/"+action,headers=auth(user),json={}).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            codes = list(pool.map(decide,pair))
        assert codes.count(200) == 1 and set(codes) <= {200,400,403,409}, codes
        final = read(http,a,pid)["status"]
        if final == "active":
            assert read(http,b,pid)["funds"] == "frozen"
        else:
            released(pid,final)
    print("PASS concurrent confirm/exit and cancel/exit each have exactly one winner",flush=True)
    pid = create()
    page("lost-confirm",pid,"owner")
    assert read(http,b,pid)["status"] == "active"
    post(a,BASE+"/"+pid+"/doublecheck",{"action":"cancel"},409)
    print("PASS lost confirmation response recovered active state, stale cancellation blocked",flush=True)

    waiting = "waiting_double_check"
    active_abandon = {"confirmation": True, "expected_status": "active"}
    legacy = {"confirmation": True}
    current = BASE+"/"+pid
    original = snapshot()
    for user in (a,b):
        post(user, current+"/abandon", legacy, 409)
        post(user, current+"/abandon", dict(legacy, expected_status=waiting), 409)
    post(c, current+"/abandon", active_abandon, 403)
    post(a, current+"/cancel?expected_status="+waiting, expected=409)
    post(b, current+"/reject?expected_status="+waiting, expected=409)
    post(b, current+"/abandon", dict(active_abandon, confirmation=False), 400)
    assert snapshot() == original
    print("PASS active plan rejects missing, stale or unauthorized decisions without money movement",flush=True)

    for verb, actor in (("cancel",a), ("reject",b), ("abandon",a), ("legacy",a)):
        pid = create()
        current = BASE+"/"+pid
        original = snapshot()
        post(a, current+"/abandon", active_abandon, 409)
        post(b, current+"/reject?expected_status=pending", expected=409)
        post(c, current+"/reject?expected_status="+waiting, expected=403)
        assert snapshot() == original
        route = current+"/"+verb+"?expected_status="+waiting
        body = None
        if verb in ("legacy","abandon"):
            route = current+"/abandon"
            body = legacy if verb == "legacy" else dict(legacy, expected_status=waiting)
        barrier = Barrier(2)

        def race(confirm):
            barrier.wait(timeout=5)
            return http.post(current+"/confirm" if confirm else route,
                             headers=auth(a if confirm else actor),json=None if confirm else body).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            codes = list(pool.map(race,(True,False)))
        assert codes in ([200,409],[400,200]), (verb,codes)
        original = snapshot()
        assert http.post(route,headers=auth(actor),json=body).status_code in (400,403,409)
        assert original == snapshot()
        if codes[0] == 200:
            assert read(http,actor,pid)["funds"] == "frozen"
            assert sql("SELECT count(*) FROM transactions WHERE related_plan_id=:p",p=pid) == [(2,)]
        else:
            released(pid, "rejected" if verb == "reject" else "cancelled")
    assert sql("SELECT count(*) FROM transactions WHERE type='TRANSFER'") == [(0,)]
    print("PASS concurrent confirm v cancel/exit/guarded and legacy abandon, delayed repeats never forfeit",flush=True)

    pid = create()
    current = BASE+"/"+pid
    post(a,current+"/confirm")
    original = snapshot()
    # Force the final state write to fail after both releases and transfer have flushed.
    sql("ALTER TABLE betting_plans ADD CONSTRAINT fail_final CHECK (status <> 'CANCELLED') NOT VALID")
    post(a,current+"/abandon",active_abandon,500)
    assert original == snapshot()
    sql("ALTER TABLE betting_plans DROP CONSTRAINT fail_final")
    barrier = Barrier(2)

    def forfeit(_):
        barrier.wait(timeout=5)
        return http.post(current+"/abandon",headers=auth(a),json=active_abandon).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(forfeit,range(2))) == [200,409]
    assert sql("SELECT user_id, amount FROM transactions WHERE related_plan_id=:p AND type='TRANSFER' "
               "ORDER BY amount",p=pid) == [(a["user_id"],-7.25),(b["user_id"],7.25)]
    assert read(http,a,pid)["funds"] == "see_settlement"
    print("PASS explicit active forfeiture rollback and double-submit preserve one transfer pair",flush=True)


def after(http, engine, text, origin):
    a,b,c = [http.post("/api/auth/login",json=profile(name)).json() for name in USERS]
    with engine.connect() as db:
        plans = db.execute(text("SELECT id,status::text,activated_at FROM betting_plans")).all()
        active = sum(state == "ACTIVE" for _,state,_ in plans)
        assert len(plans) == 15 and active >= 1
        for actor in (a,b,c):
            held = 0 if actor is c else 7.25*active
            assert db.execute(text("SELECT available_balance,frozen_balance FROM balances WHERE user_id=:u"),
                              {"u":actor["user_id"]}).one() == (
                                  (92.75 if actor is a else 107.25 if actor is b else 100)-held,held)
        for pid,state,activated in plans:
            read(http,c,pid,404)
            owner = read(http,a,pid)
            assert owner["status"] == state.lower()
            assert owner["funds"] == ("frozen" if state == "ACTIVE" else "see_settlement" if activated else "released")
        assert http.get(BASE+"/me/progress", headers=auth(c)).json()["plans"] == []
    print("PASS PostgreSQL + server restart, 3 logins, 15 plan states and wallets reconciled",flush=True)
