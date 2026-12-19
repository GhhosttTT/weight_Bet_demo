from fastapi.testclient import TestClient

from app.main import app


def test_locale_prefers_explicit_user_override_over_ip():
    client = TestClient(app)
    response = client.get(
        "/api/config/locale",
        params={"lang": "en"},
        headers={"CF-IPCountry": "CN", "Accept-Language": "zh-CN"},
    )
    assert response.status_code == 200
    assert response.json()["language"] == "en-US"
    assert response.json()["source"] == "query"
    assert response.headers["content-language"] == "en-US"


def test_locale_uses_ip_country_then_accept_language():
    client = TestClient(app)
    assert client.get("/api/config/locale", headers={"CF-IPCountry": "CN", "Accept-Language": "en-US"}).json()["language"] == "zh-CN"
    assert client.get("/api/config/locale", headers={"CF-IPCountry": "US", "Accept-Language": "zh-CN"}).json()["language"] == "en-US"
    assert client.get("/api/config/locale", headers={"CF-IPCountry": "XX", "Accept-Language": "en-US;q=1,zh-CN;q=0.5"}).json()["language"] == "en-US"
