"""Verify the isolated preview, without changing wallets or submitting health data."""
import argparse
from pathlib import Path

import httpx


def checked(response):
    response.raise_for_status()
    return response.json()


def verify(client):
    status = checked(client.get("/health"))
    if status.get("preview") != "two-player-v1" or status.get("payments") != "off":
        raise RuntimeError("Unexpected service version")
    for path in ["auth/register", "payments/charge", "payments/withdraw", "payments/setup-intent"]:
        if client.post("/api/" + path, json={}).status_code != 404:
            raise RuntimeError(f"Unexpected public route: {path}")
    if client.get("/api/me/pending-actions").status_code not in (401, 403):
        raise RuntimeError("Missing authentication check")
    accounts = Path(__file__).resolve().parents[1] / "dist" / "preview-accounts.txt"
    lines = accounts.read_text().splitlines()[1:]
    if len(lines) != 2:
        raise RuntimeError("Expected two demo accounts")
    for line in lines:
        email, password = line.split()
        login = client.post("/api/auth/login", json={"email": email, "password": password})
        session = checked(login)
        uid = session["user_id"]
        headers = {"Authorization": "Bearer " + session["access_token"]}
        def read(path):
            return checked(client.get("/api/" + path, headers=headers))
        plans = read(f"betting-plans/users/{uid}/plans")
        balance = read(f"payments/users/{uid}/balance")
        read("me/pending-actions")
        print(email, len(plans), balance["available_balance"], balance["frozen_balance"])
        if len(plans) < 5:
            raise RuntimeError("Incomplete seeded plans")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--local", action="store_true")
    args = parser.parse_args()
    origin = "http://127.0.0.1:18992" if args.local else "https://weight-bet-check-6b80ae5.onrender.com"
    with httpx.Client(base_url=origin, timeout=100, trust_env=not args.local) as client:
        verify(client)
