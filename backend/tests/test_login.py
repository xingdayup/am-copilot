"""Single-user session tests. All requests are served by an isolated local app."""
import pytest
from fastapi.testclient import TestClient

from app import auth
from app.config import get_settings
from app.main import app

LOGIN = "/api/auth/login"
STATUS = "/api/auth/status"
LOGOUT = "/api/auth/logout"
ACCOUNT = {"username": "测试顾问", "password": "test-only-password"}


@pytest.fixture
def enabled(monkeypatch):
    monkeypatch.setenv("DEMO_USER", ACCOUNT["username"])
    monkeypatch.setenv("DEMO_PASSWORD", ACCOUNT["password"])
    get_settings.cache_clear()


def test_open_by_default():
    with TestClient(app) as client:
        assert not client.get(STATUS).json()["enabled"]
        assert client.get("/api/stats").status_code == 200
        assert client.post(LOGIN, json=ACCOUNT).status_code == 400


@pytest.mark.parametrize("key", ["DEMO_USER", "DEMO_PASSWORD"])
def test_incomplete_fails_closed(monkeypatch, key):
    monkeypatch.setenv(key, "test-only")
    get_settings.cache_clear()
    with TestClient(app) as client:
        for path in (STATUS, LOGIN, "/api/stats"):
            response = client.get(path)
            assert response.status_code == 503
            assert "登录配置不完整" in response.json()["detail"]
            assert "test-only" not in response.text


def test_all_business_routes_require_session(enabled):
    with TestClient(app) as client:
        assert client.get(STATUS).json()["username"] is None
        for path in ("stats", "topics", "cases", "cases/CASE000001", "materials"):
            r = client.get("/api/" + path)
            assert r.status_code == 401 and "www-authenticate" not in r.headers
        for path in ("chat", "chat/stream", "preview_case", "add_case"):
            assert client.post("/api/" + path, json={}).status_code == 401
        assert client.post(LOGIN, json=ACCOUNT, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
        for key in ACCOUNT:
            r = client.post(LOGIN, json={**ACCOUNT, key: "wrong"})
            assert r.status_code == 401 and not r.cookies
            assert ACCOUNT["password"] not in r.text


def test_refresh_logout_and_replay(enabled):
    with TestClient(app) as client:
        login = client.post(LOGIN, json=ACCOUNT)
        assert login.status_code == 200
        assert login.json()["expires_in"] == 8 * 3600
        cookie = login.headers["set-cookie"].lower()
        assert all(s in cookie for s in ("httponly", "samesite=strict", "max-age=28800", "path=/api"))
        assert ACCOUNT["password"] not in login.text
        token = client.cookies.get(auth.COOKIE)
        assert token not in login.text
        assert client.get(STATUS).json()["username"] == ACCOUNT["username"]
        assert client.get("/api/stats").headers["cache-control"] == "no-store"
        question = {"message": "如何邀请新朋友参加读书会？"}
        assert client.post("/api/chat", json=question).json()["answer"]
        assert "event: done" in client.post("/api/chat/stream", json=question).text
        assert not client.post(LOGOUT).json()["authenticated"]
        assert not client.cookies.get(auth.COOKIE)
        client.cookies.set(auth.COOKIE, token)
        assert client.get("/api/stats").status_code == 401
        assert not client.get(STATUS).json()["authenticated"]


def test_expiration_and_restart(enabled, monkeypatch):
    now = 10000
    monkeypatch.setattr(auth, "monotonic", lambda: now)
    with TestClient(app, base_url="https://testserver") as client:
        assert "Secure" in client.post(LOGIN, json=ACCOUNT).headers["set-cookie"]
        now += auth.TTL - 1
        assert client.get(STATUS).json()["expires_in"] == 1
        now += 1
        assert client.get("/api/cases").status_code == 401
        assert not client.get(STATUS).json()["authenticated"]
        client.post(LOGIN, json=ACCOUNT)
        token = client.cookies.get(auth.COOKIE)
    with TestClient(app) as restarted:
        restarted.cookies.set(auth.COOKIE, token)
        assert restarted.get("/api/stats").status_code == 401
