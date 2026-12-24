from fastapi.testclient import TestClient

from app.main import app


def test_android_app_links_endpoint_uses_release_identity(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "ANDROID_APPLICATION_ID", "com.example.weightbet")
    monkeypatch.setattr(
        settings,
        "ANDROID_APP_LINK_SHA256_CERT_FINGERPRINT",
        "AA:BB:CC:DD:EE:FF:00:11:22:33:44:55:66:77:88:99:AA:BB:CC:DD:EE:FF:00:11:22:33:44:55:66:77:88:99",
    )
    response = TestClient(app).get("/.well-known/assetlinks.json")

    assert response.status_code == 200
    payload = response.json()[0]
    assert payload["target"]["package_name"] == "com.example.weightbet"
    assert payload["target"]["sha256_cert_fingerprints"]
    assert "delegate_permission/common.handle_all_urls" in payload["relation"]


def test_apple_universal_links_endpoint_uses_team_and_bundle_identity(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "IOS_APPLE_TEAM_ID", "A1B2C3D4E5")
    monkeypatch.setattr(settings, "IOS_BUNDLE_ID", "com.example.weightbet")
    response = TestClient(app).get("/.well-known/apple-app-site-association")

    assert response.status_code == 200
    details = response.json()["applinks"]["details"][0]
    assert details["appIDs"] == ["A1B2C3D4E5.com.example.weightbet"]
    assert details["components"] == [{"/": "/register*"}]


def test_web_register_fallback_preserves_referral_code():
    response = TestClient(app).get(
        "/register?ref=share-token-1&utm_source=wechat&utm_campaign=winter"
    )

    assert response.status_code == 200
    assert "创建你的第一个目标" in response.text
    assert "name='referral_code' value='share-token-1'" in response.text
    assert 'const attributionSource="wechat"' in response.text
    assert 'const attributionCampaign="winter"' in response.text
    assert "data.growth_source=attributionSource" in response.text
    assert "data.growth_campaign=attributionCampaign||undefined" in response.text
    assert "账号已准备好，点击下方按钮继续创建目标" in response.text
    assert "id='continue-app'" in response.text
    assert "/api/auth/handoff" in response.text
    assert "/api/auth/register" in response.text


def test_web_register_shows_google_only_when_web_client_is_configured(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "GOOGLE_WEB_CLIENT_ID", "1234567890-web.apps.googleusercontent.com")
    response = TestClient(app).get("/register?ref=share-token-1")

    assert "accounts.google.com/gsi/client" in response.text
    assert "handleGoogleCredential" in response.text
    assert "data-client_id='1234567890-web.apps.googleusercontent.com'" in response.text
    assert "api/auth/google" in response.text
    assert "connect-src 'self' https://accounts.google.com" in response.headers["content-security-policy"]


def test_web_handoff_fallback_continues_into_first_plan_creation():
    code = "handoff-code-abcdefghijklmnopqrstuvwxyz-123456"
    register = TestClient(app).get(f"/register?handoff={code}")

    assert register.status_code == 200
    assert "location.replace('/create-plan?handoff=" in register.text
    assert register.headers["cache-control"] == "no-store, max-age=0"

    create_plan = TestClient(app).get(f"/create-plan?handoff={code}")
    assert create_plan.status_code == 200
    assert "/api/auth/handoff/redeem" in create_plan.text
    assert "/api/betting-plans" in create_plan.text
    assert "name='invitee_email'" in create_plan.text
    assert "data.invitee_email" in create_plan.text
    assert "创建我的目标" in create_plan.text


def test_web_register_fallback_supports_existing_account_login():
    response = TestClient(app).get("/register?ref=existing-account-token")
    assert response.status_code == 200
    assert "已有账号？登录后继续" in response.text
    assert "/api/auth/login" in response.text
    assert "/api/auth/handoff" in response.text
    assert "script-src 'self' 'unsafe-inline'" in response.headers["content-security-policy"]


def test_web_invitation_handoff_has_acceptance_form():
    code = "handoff-code-abcdefghijklmnopqrstuvwxyz-123456"
    response = TestClient(app).get(f"/accept-invite?handoff={code}")

    assert response.status_code == 200
    assert "接受好友的目标" in response.text
    assert "/api/invitations/join-options" in response.text
    assert "/api/invitations?status=pending" not in response.text
    assert code not in response.text
    assert "auth.invitation_id" in response.text
    assert "/api/betting-plans/" in response.text
    assert "接受这个目标" in response.text
    assert response.headers["cache-control"] == "private, no-store, max-age=0"


def test_invite_registration_keeps_link_out_of_scripts():
    marker = "</script><b>untrusted</b>"
    response = TestClient(app).get("/register", params={
        "ref": "invite:" + marker, "utm_source": marker, "utm_campaign": marker,
    })
    assert response.status_code == 200
    assert marker not in response.text
    assert "请用收到邀请的邮箱" in response.text
    assert "invitation_token:referralCode.slice(7)" in response.text
    assert "no-store" in response.headers["cache-control"]


def test_reload_after_handoff_removed_offers_recovery():
    response = TestClient(app).get("/accept-invite")
    assert response.status_code == 200
    assert "请重新打开好友发送的邀请链接" in response.text
    assert "重新登录" in response.text
