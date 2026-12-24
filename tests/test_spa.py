"""Angular app is served for client-side routes; built files are served as files; API 404s stay JSON."""
import pytest
from fastapi.testclient import TestClient

from src.core import config


@pytest.fixture()
def client(temp_db, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "JWT_SECRET", "t" * 64)
    import src.web.app as web
    from src.core.auth import issue_token
    spa = tmp_path / "app"
    spa.mkdir()
    (spa / "index.html").write_text("<app-root></app-root>", encoding="utf-8")
    (spa / "main-abc.js").write_text("console.log(1)", encoding="utf-8")
    monkeypatch.setattr(web, "SPA_DIR", spa)
    c = TestClient(web.app)
    c.cookies.set("ai_token", issue_token("alice"))
    return c


def test_client_routes_get_the_app_shell(client):
    for path in ("/", "/recall", "/plan/daily", "/admin/users"):
        r = client.get(path)
        assert r.status_code == 200 and "<app-root>" in r.text, path


def test_built_files_and_missing_assets(client):
    assert client.get("/main-abc.js").text == "console.log(1)"
    assert client.get("/chunk-missing.js").status_code == 404
    assert client.get("/../.env").status_code in (404, 200) and ".env" not in client.get("/../.env").text


def test_api_404_is_not_the_app(client):
    r = client.get("/api/does-not-exist")
    assert r.status_code == 404 and "app-root" not in r.text


def test_signed_out_is_sent_to_login(temp_db, monkeypatch):
    import src.web.app as web
    r = TestClient(web.app).get("/recall", follow_redirects=False)
    assert r.status_code in (302, 303, 307) and "/login" in r.headers["location"]
