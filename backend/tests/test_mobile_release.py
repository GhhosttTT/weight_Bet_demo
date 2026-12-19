"""Offline checks for the mobile release entry point."""

import os
from pathlib import Path
import subprocess
import sys

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / "scripts/build_mobile.py"


def check(api="https://API.weight-demo.net/", app="https://join.weight-demo.net"):
    return subprocess.run(
        [sys.executable, SCRIPT, "check"], text=True, capture_output=True,
        env=dict(os.environ, PUBLIC_API_URL=api, PUBLIC_APP_URL=app),
    )


def test_public_hosts_normalized_for_both_builds():
    result = check()
    assert result.returncode == 0
    assert result.stdout.splitlines()[-2:] == [
        "PUBLIC_API_HOST=api.weight-demo.net",
        "APP_LINK_HOST=join.weight-demo.net",
    ]


@pytest.mark.parametrize("url", [
    "", "http://api.weight-demo.net", "https://api.example.com",
    "https://127.0.0.1", "https://host.test", "https://sub.localhost",
    "https://foo.invalid", "https://weightbet.app", "https://host:443",
    "https://api.weight-demo.net/api", "https://me:private@api.weight-demo.net",
    "https://api.weight-demo.net/?key=private", "https://api.weight-demo.net#private",
    "https://bad-.net", "https://a.b.net\nPRIVATE=leak",
])
def test_invalid_origin_is_rejected_without_echoing_credentials(url):
    for field in ("api", "app"):
        result = check(**{field: url})
        assert result.returncode != 0
        assert "PUBLIC_" + field.upper() + "_URL" in result.stderr
        assert "private" not in (result.stderr + result.stdout).lower()
