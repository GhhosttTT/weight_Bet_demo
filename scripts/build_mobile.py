"""Build mobile release artifacts using only the two public HTTPS origins."""

import argparse
import os
from pathlib import Path
import re
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
ORIGIN = re.compile(rf"https://((?:{LABEL}\.)+[a-z]{{2,63}})/?", re.ASCII | re.I)
RESERVED = (
    "localhost", "local", "invalid", "test", "example", "internal",
    "example.com", "example.org", "example.net", "weightbet.app",
)


def host(name, value):
    match = ORIGIN.fullmatch(value)
    if not match:
        raise ValueError(f"{name} must be an HTTPS origin with no credentials, path or port")
    hostname = match[1].lower()
    if len(hostname) > 253 or any(
        hostname == domain or hostname.endswith("." + domain) for domain in RESERVED
    ):
        raise ValueError(f"{name} requires a real public domain")
    return hostname


def build_settings(env):
    return [
        "PUBLIC_API_HOST=" + host("PUBLIC_API_URL", env.get("PUBLIC_API_URL", "")),
        "APP_LINK_HOST=" + host("PUBLIC_APP_URL", env.get("PUBLIC_APP_URL", "")),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "android", "ios"))
    action = parser.parse_args().action
    try:
        settings = build_settings(os.environ)
    except ValueError as exc:
        parser.error(str(exc))
    if action == "check":
        print("Validated host syntax only. DNS and service availability were not checked.")
        print(*settings, sep="\n")
        return 0
    if action == "android":
        if not (ROOT / "android/app/google-services.json").is_file():
            parser.error("Missing android/app/google-services.json")
        if not all(os.getenv("ANDROID_" + name, "").strip() for name in (
            "KEYSTORE_PATH", "KEYSTORE_PASSWORD", "KEY_ALIAS", "KEY_PASSWORD",
        )):
            parser.error("Missing Android release signing settings")
        wrapper = "gradlew.bat" if os.name == "nt" else "gradlew"
        cmd = [str(ROOT / "android" / wrapper), "--no-daemon",
               *("-P" + setting for setting in settings),
               ":app:assembleRelease", ":app:bundleRelease"]
    else:
        team = os.getenv("IOS_APPLE_TEAM_ID", "")
        if not re.fullmatch("[A-Z0-9]{10}", team):
            parser.error("Missing or invalid IOS_APPLE_TEAM_ID")
        cmd = ["xcodebuild", "-workspace", "WeightLossBetting.xcworkspace",
               "-scheme", "WeightLossBetting", "-configuration", "Release",
               "-destination", "generic/platform=iOS", "-archivePath",
               "build/WeightLossBetting.xcarchive", "DEVELOPMENT_TEAM=" + team,
               *settings, "archive"]
    return subprocess.run(cmd, cwd=ROOT / action).returncode


if __name__ == "__main__":
    sys.exit(main())
