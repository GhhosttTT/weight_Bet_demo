"""Exercise the two-player API on a disposable database, optionally serve it locally."""
import argparse
import base64
import os
from pathlib import Path
import secrets
import sys
import tempfile
from datetime import datetime, timedelta, timezone

BACKEND = Path(__file__).resolve().parents[1] / "backend"


def verify_photo(client, check_id, token):
    # One-pixel PNG, no personal images.
    data = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    )
    headers = {"Authorization": f"Bearer {token}"}
    path = f"/api/check-ins/{check_id}/photo"
    client.post(path + "/upload", headers=headers, files={"photo": ("test.png", data, "image/png")}).raise_for_status()
    if client.get(path, headers=headers).content != data or client.get(path).status_code not in (401, 403):
        raise RuntimeError("Private photo round-trip failed")


def exercise(client, password):
    def call(path, token=None, *, method="POST", **payload):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        response = client.request(method, "/api/" + path, headers=headers, json=payload or None)
        if not response.is_success:
            raise RuntimeError(f"{path}: HTTP {response.status_code} {response.text[:250]}")
        return response.json()

    accounts = []
    for name in ("alice", "bob"):
        email = name + "@example.com"
        uid = call("auth/register", email=email, password=password, nickname=name,
                   gender="other", age=30, height=175, current_weight=80)["user_id"]
        token = call("auth/login", email=email, password=password)["access_token"]
        method = "demo_" + name
        call(f"users/{uid}/payment-methods", token, payment_method_id=method)
        call("payments/charge", token, amount=500, payment_method_id=method)
        accounts.append((uid, token))

    def balances(expected, frozen):
        for (uid, token), amount in zip(accounts, expected):
            wallet = call(f"payments/users/{uid}/balance", token, method="GET")
            actual = (wallet["available_balance"], wallet["frozen_balance"])
            if actual != (amount, frozen):
                raise RuntimeError(f"Expected {(amount, frozen)}, got {actual}")

    a, b = [account[1] for account in accounts]
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    totals = [500, 500]
    balances(totals, 0)
    for i, outcome in enumerate([(True, True), (True, False), (False, True), (False, False), None]):
        end = now + timedelta(days=7 if outcome is None else i - 5)
        start = end - timedelta(days=28)
        plan = call("betting-plans", a, participant_email="bob@example.com", bet_amount=100,
                    start_date=start.isoformat(), end_date=end.isoformat(),
                    description=f"DEMO {i+1}", initial_weight=80, target_weight=79,
                    creator_initial_weight=80, creator_target_weight=79, creator_target_weight_loss=1)
        pid = plan["id"]
        call(f"betting-plans/{pid}/accept", b, initial_weight=80, target_weight=79, target_weight_loss=1)
        call(f"betting-plans/{pid}/confirm", a)
        balances([x - 100 for x in totals], 100)
        if outcome is None:
            print(f"Active challenge ready. Available {totals[0] - 100} each, frozen 100 each.")
            return
        for token, success in zip((a, b), outcome):
            record = call("check-ins", token, plan_id=pid, check_in_date=end.date().isoformat(),
                          weight=79 if success else 80)
            if i == 0:
                verify_photo(client, record["id"], token)
        path = f"settlement-choices/{pid}"
        for token, (own, other) in ((a, outcome), (b, outcome[::-1])):
            call(path, token, self_achieved=own, opponent_achieved=other)
        for j, success in enumerate(outcome):
            totals[j] += (0 if success else -10) if outcome[0] == outcome[1] else (100 if success else -100)
        balances(totals, 0)
        call(path + "/match", a)
        balances(totals, 0)
        print(f"{outcome}: {totals}, frozen 0, repeat match unchanged", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve", action="store_true", help="Keep demo API on 127.0.0.1:18080")
    args = parser.parse_args()
    from alembic import command
    from alembic.config import Config
    from fastapi.testclient import TestClient

    sys.path.insert(0, str(BACKEND))
    with tempfile.TemporaryDirectory(prefix="weight-bet-demo-") as tmp:
        os.chdir(tmp)
        # Never inherit connected services, SMTP or payment credentials.
        for key in list(os.environ):
            if key not in {"PATH", "LANG", "HOME", "TMPDIR", "SYSTEMROOT"}:
                del os.environ[key]
        os.environ.update(WEIGHT_BET_SKIP_DOTENV="1", ENVIRONMENT="development", PAYMENT_PROVIDER="demo",
                          SECRET_KEY=secrets.token_hex(32), REDIS_URL="redis://127.0.0.1:1/0",
                          DATABASE_URL=f"sqlite:///{tmp}/demo.db")
        cfg = Config(str(BACKEND / "alembic.ini"))
        cfg.set_main_option("script_location", str(BACKEND / "alembic"))
        command.upgrade(cfg, "head")
        from app.main import app
        from app import check_in_photos
        check_in_photos.UPLOAD_ROOT = Path(tmp) / "photos"
        password = "Qa9" + secrets.token_hex(8)
        with TestClient(app) as client:
            exercise(client, password)
        if args.serve:
            import uvicorn
            print("DEMO ONLY | alice@example.com / bob@example.com | password:", password, flush=True)
            uvicorn.run(app, host="127.0.0.1", port=18080)


if __name__ == "__main__":
    main()
