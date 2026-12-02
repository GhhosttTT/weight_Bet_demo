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
