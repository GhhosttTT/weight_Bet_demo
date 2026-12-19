"""Validate deployed settings before migration without disclosing secret values."""

import argparse
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit

from pydantic import ValidationError


def check(values):
    """Use the same settings and validation as the server, plus release-only checks."""
    environment = values.get("ENVIRONMENT", "").strip().lower()
    if environment not in {"production", "prod", "staging"}:
        return ["ENVIRONMENT must be production, prod or staging"]

    errors = []
    required = (
        "DATABASE_URL", "REDIS_URL", "SECRET_KEY", "ALLOWED_HOSTS", "ALLOWED_ORIGINS",
        "PUBLIC_API_URL", "PUBLIC_APP_URL", "GOOGLE_CLIENT_IDS",
        "ANDROID_APP_LINK_SHA256_CERT_FINGERPRINT", "IOS_APPLE_TEAM_ID",
        "STRIPE_SECRET_KEY", "STRIPE_PUBLISHABLE_KEY", "STRIPE_WEBHOOK_SECRET",
        "STRIPE_CONNECT_RETURN_URL", "STRIPE_CONNECT_REFRESH_URL",
        "STRIPE_CONNECT_COUNTRY", "STRIPE_CURRENCY",
    )
    for name in required:
        value = values.get(name, "").strip().lower()
        if not value:
            errors.append(f"missing {name}")
        elif any(marker in value for marker in ("replace-with-", "replace_me", "dummy", "your_", "your-")):
            errors.append(f"placeholder value in {name}")

    try:
        from app.config import Settings, validate_runtime_configuration
        settings = Settings(_env_file=None, **{k: v for k, v in values.items() if k in Settings.model_fields})
        validate_runtime_configuration(settings)
    except ValidationError as exc:
        # ValidationError's default repr can include raw input values.
        return errors + ["invalid setting: " + str(item["loc"][0]) for item in exc.errors()]
    except RuntimeError as exc:
        return errors + [str(exc)]

    if not settings.DATABASE_URL.startswith(("postgresql://", "postgresql+psycopg2://")):
        errors.append("DATABASE_URL must use PostgreSQL")
    if not settings.REDIS_URL.startswith(("redis://", "rediss://")):
        errors.append("REDIS_URL must use Redis")
    mode = "test" if environment == "staging" else "live"
    for name, prefix in (("STRIPE_SECRET_KEY", "sk"), ("STRIPE_PUBLISHABLE_KEY", "pk")):
        if not values.get(name, "").startswith(f"{prefix}_{mode}_"):
            errors.append(f"{name} must use {mode} mode")
    if not settings.STRIPE_WEBHOOK_SECRET.startswith("whsec_"):
        errors.append("invalid STRIPE_WEBHOOK_SECRET")

    for name in ("PUBLIC_API_URL", "PUBLIC_APP_URL", "STRIPE_CONNECT_RETURN_URL", "STRIPE_CONNECT_REFRESH_URL"):
        try:
            parsed = urlsplit(values.get(name, ""))
            host = parsed.hostname or ""
            if (
                parsed.scheme != "https" or not host or parsed.username is not None
                or host.endswith((".example", ".invalid", ".localhost", ".example.com"))
                or host in {"localhost", "127.0.0.1", "::1", "example.com"}
            ):
                errors.append(f"invalid public endpoint for {name}")
            if name == "PUBLIC_API_URL" and host not in settings.allowed_hosts_list:
                errors.append("PUBLIC_API_URL hostname must be in ALLOWED_HOSTS")
        except ValueError:
            errors.append(f"invalid URL for {name}")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compose", action="store_true", help="Read Compose config JSON from stdin")
    args = parser.parse_args()
    values = os.environ
    if args.compose:
        try:
            values = json.load(sys.stdin)["services"]["api"]["environment"]
        except (KeyError, TypeError, ValueError):
            print("Could not read Compose API settings", file=sys.stderr)
            return 1
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    errors = check(values)
    if errors:
        print("Release preflight failed:", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 1
    print("Release preflight passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
