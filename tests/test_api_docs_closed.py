"""Security: the OpenAPI schema and doc pages are not served unless API_DOCS=1 (QC finding 2026-12-26).
With docs off these paths fall through to the SPA catch-all, which sends a stranger to /login."""
from fastapi.testclient import TestClient

from src.web import app as web


def test_docs_and_schema_are_closed():
    client = TestClient(web.app)
    assert web.app.openapi_url is None and web.app.docs_url is None and web.app.redoc_url is None
    for path in ("/docs", "/redoc", "/openapi.json"):
        r = client.get(path, follow_redirects=False)
        assert r.status_code in (302, 404), path
        assert "openapi" not in r.text.lower() and "/api/admin" not in r.text, path
