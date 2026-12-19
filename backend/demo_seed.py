"""Seed synthetic challenges and verify outcomes before accepting traffic."""
import base64
from datetime import datetime, timedelta, timezone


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
        plan = call("betting-plans", a, invitee_email="bob@example.com", bet_amount=100,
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
