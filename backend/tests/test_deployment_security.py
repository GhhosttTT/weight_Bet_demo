"""Exercise the packaged release and pre-migration configuration checks offline."""
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

import pytest


ROOT = Path(__file__).resolve().parents[2]


def test_render_production_does_not_enable_demo_payment():
    render = (ROOT / "render.yaml").read_text(encoding="utf-8")
    assert "key: PAYMENT_PROVIDER\n        value: stripe" in render
    # The Render hostname is assigned at provisioning and must not be guessed.
    for key in ("PUBLIC_API_URL", "PUBLIC_APP_URL", "ALLOWED_HOSTS", "ALLOWED_ORIGINS",
                "STRIPE_CONNECT_RETURN_URL", "STRIPE_CONNECT_REFRESH_URL",
                "STRIPE_CONNECT_COUNTRY", "STRIPE_CURRENCY"):
        assert f"key: {key}\n        sync: false" in render
    assert "weightbet.app" not in render
    assert "key: STRIPE_SECRET_KEY\n        sync: false" in render
    assert "key: STRIPE_WEBHOOK_SECRET\n        sync: false" in render


def test_ecs_archive_only_contains_runtime_files():
    payload = subprocess.check_output([sys.executable, ROOT / "scripts/package_backend.py", "-"])
    with tarfile.open(fileobj=io.BytesIO(payload)) as archive:
        names = set(archive.getnames())
        assert all(item.isfile() for item in archive)
        assert names == {
            ".dockerignore", "docker-compose.production.yml", "backend/Dockerfile",
            "backend/requirements.txt", "backend/alembic.ini", "backend/alembic/env.py",
            "backend/admin/index.html", "backend/scripts/release_preflight.py",
            "backend/web/delete-account.html",
            *(p.relative_to(ROOT).as_posix() for p in (ROOT / "backend/app").rglob("*.py")),
            *(p.relative_to(ROOT).as_posix() for p in (ROOT / "backend/alembic/versions").glob("*.py")),
        }
        assert "backend/app/main.py" in names
        assert not any("/uploads/" in n or "/logs/" in n for n in names)


def deployment_settings():
    return dict(
        ENVIRONMENT="production", POSTGRES_PASSWORD="local-fixture-only",
        SECRET_KEY="test-secret-not-for-a-real-server-000", ALLOWED_HOSTS="api.weight.test",
        ALLOWED_ORIGINS="https://app.weight.test", PUBLIC_API_URL="https://api.weight.test",
        PUBLIC_APP_URL="https://app.weight.test", GOOGLE_CLIENT_IDS="12345-web.apps.googleusercontent.com",
        ANDROID_APP_LINK_SHA256_CERT_FINGERPRINT=":".join(["AA"] * 32), IOS_APPLE_TEAM_ID="A123456789",
        STRIPE_SECRET_KEY="sk_live_fixture", STRIPE_PUBLISHABLE_KEY="pk_live_fixture",
        STRIPE_WEBHOOK_SECRET="whsec_fixture", STRIPE_CONNECT_COUNTRY="US", STRIPE_CURRENCY="usd",
        STRIPE_CONNECT_RETURN_URL="https://app.weight.test/complete",
        STRIPE_CONNECT_REFRESH_URL="https://app.weight.test/retry",
    )


def preflight(values):
    return subprocess.run(
        [sys.executable, ROOT / "backend/scripts/release_preflight.py", "--compose"],
        input=json.dumps({"services": {"api": {"environment": values}}}),
        text=True, capture_output=True, check=False,
    )


def test_composed_api_can_pass_the_actual_release_check():
    if shutil.which("docker-compose"):
        compose = ["docker-compose"]
    elif shutil.which("docker") and subprocess.call(["docker", "compose", "version"]) == 0:
        compose = ["docker", "compose"]
    else:
        pytest.skip("Compose CLI unavailable")
    config = json.loads(subprocess.check_output(
        [*compose, "--env-file", os.devnull, "-f", ROOT / "docker-compose.production.yml", "config", "--format", "json"],
        env={"PATH": os.environ["PATH"], **deployment_settings()},
    ))
    api = config["services"]["api"]
    result = preflight(api["environment"])
    assert result.returncode == 0, result.stderr
    assert api["ports"][0]["host_ip"] == "127.0.0.1"
    assert any(volume["target"] == "/app/backend/uploads" for volume in api["volumes"])
    assert api["depends_on"]["redis"]["condition"] == "service_healthy"
    compile(api["healthcheck"]["test"][-1], "healthcheck", "exec")


@pytest.mark.parametrize("changes,field", [
    ({"STRIPE_SECRET_KEY": "sk_test_wrong_mode"}, "STRIPE_SECRET_KEY"),
    ({"ENVIRONMENT": "staging"}, "STRIPE_SECRET_KEY"),
    ({"ENVIRONMENT": "prodution"}, "ENVIRONMENT"),
    ({"ALLOWED_HOSTS": "wrong.weight.test"}, "ALLOWED_HOSTS"),
    ({"STRIPE_CONNECT_RETURN_URL": ""}, "STRIPE_CONNECT_RETURN_URL"),
    ({"SECRET_KEY": "replace-with-an-unsafe-secret-that-is-long"}, "SECRET_KEY"),
    ({"DEBUG": "bad-sensitive-setting-123"}, "DEBUG"),
    ({"PAYMENT_PROVIDER": "demo"}, "stripe"),
])
def test_invalid_release_stops_without_leaking_settings(changes, field):
    values = dict(deployment_settings(), DATABASE_URL="postgresql://user:private@db/weight",
                  REDIS_URL="redis://redis:6379/0", ALLOW_LEGACY_ACCESS_TOKENS="false",
                  PAYMENT_PROVIDER="stripe")
    values.update(changes)
    result = preflight(values)
    assert result.returncode == 1
    assert field in result.stderr
    for key in ("SECRET_KEY", "STRIPE_SECRET_KEY", "STRIPE_WEBHOOK_SECRET", "DATABASE_URL"):
        assert values[key] not in result.stdout + result.stderr
    assert "bad-sensitive-setting-123" not in result.stdout + result.stderr
