"""
Smoke test for the AI Assistant web app (stdlib only, so it runs anywhere).

Usage:
    python scripts/smoke.py --base http://localhost:8000
    python scripts/smoke.py --base https://ai.kaitr.dev --expect-secure

Credentials come from env vars (never from the command line, so they stay out of shell history):
    SMOKE_ADMIN_USER / SMOKE_ADMIN_PASS    required
    SMOKE_MEMBER_USER / SMOKE_MEMBER_PASS  optional: enables the 403 check

Exit code 0 = all checks passed, 1 = at least one failed.
Note: the wrong-password check adds 1 failed attempt to the admin account (lockout is 5).
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # surface 30x responses instead of following them


_opener = urllib.request.build_opener(_NoRedirect)


def request(base, method, path, data=None, cookies=None):
    """Returns (status, headers, body_text). Never raises on HTTP status."""
    body = None
    headers = {"User-Agent": "ai-assistant-smoke"}
    if data is not None:
        body = urllib.parse.urlencode(data).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    if cookies:
        # sent by hand: Secure cookies would be dropped by a cookie jar on plain-HTTP localhost
        headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in cookies.items())
    req = urllib.request.Request(base + path, data=body, headers=headers, method=method)
    try:
        with _opener.open(req, timeout=15) as r:
            return r.status, r.headers, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read().decode("utf-8", "replace")


def parse_set_cookies(headers):
    """{name: (value, lowercase attribute string)} from all Set-Cookie headers."""
    out = {}
    for raw in headers.get_all("Set-Cookie") or []:
        first, _, attrs = raw.partition(";")
        name, _, value = first.strip().partition("=")
        out[name] = (value, attrs.lower())
    return out


def login(base, user, password):
    status, headers, _ = request(base, "POST", "/login", {"username": user, "password": password})
    cookies = parse_set_cookies(headers)
    return status, headers.get("Location", ""), cookies


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--expect-secure", action="store_true", help="require the Secure flag (prod over HTTPS)")
    args = ap.parse_args()
    base = args.base.rstrip("/")

    admin_user, admin_pass = os.getenv("SMOKE_ADMIN_USER"), os.getenv("SMOKE_ADMIN_PASS")
    member_user, member_pass = os.getenv("SMOKE_MEMBER_USER"), os.getenv("SMOKE_MEMBER_PASS")
    if not (admin_user and admin_pass):
        sys.exit("set SMOKE_ADMIN_USER and SMOKE_ADMIN_PASS")

    results = []

    def check(name, ok, detail=""):
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not ok else ""))

    # 1. health
    s, _, body = request(base, "GET", "/health")
    check("GET /health -> 200", s == 200 and '"ok"' in body, f"status={s}")

    # 2. pages and APIs without a cookie
    s, h, _ = request(base, "GET", "/")
    check("GET / without cookie -> 302 /login", s == 302 and h.get("Location", "").endswith("/login"), f"status={s}")
    s, _, _ = request(base, "POST", "/api/gendb")
    check("POST /api/gendb without cookie -> 401", s == 401, f"status={s}")

    # 3. wrong password
    s, loc, cookies = login(base, admin_user, admin_pass + "-wrong")
    check("login wrong password -> 303 /login?error", s == 303 and loc.startswith("/login?error"), f"status={s} loc={loc}")
    check("login wrong password sets no ai_token", "ai_token" not in cookies)

    # 4. correct password
    s, loc, cookies = login(base, admin_user, admin_pass)
    ok = s == 303 and loc == "/" and "ai_token" in cookies
    check("login admin -> 303 / with ai_token", ok, f"status={s} loc={loc} (TOTP enabled? use an account without TOTP)")
    if not ok:
        return finish(results)
    _, attrs = cookies["ai_token"]
    check("ai_token is HttpOnly", "httponly" in attrs)
    check("ai_token is SameSite=Lax", "samesite=lax" in attrs)
    if args.expect_secure:
        check("ai_token is Secure", "secure" in attrs)
    admin = {k: v for k, (v, _) in cookies.items()}

    s, _, body = request(base, "GET", "/api/me", cookies=admin)
    role = json.loads(body).get("role") if s == 200 else None
    check("GET /api/me as admin -> 200 role=admin", s == 200 and role == "admin", f"status={s} role={role}")

    s, _, body = request(base, "POST", "/api/gendb", cookies=admin)
    check("POST /api/gendb as admin -> 200", s == 200 and '"applied"' in body, f"status={s} body={body[:120]}")

    # 5. member gets 403 on admin-only routes
    if member_user and member_pass:
        s, _, cookies = login(base, member_user, member_pass)
        member = {k: v for k, (v, _) in cookies.items()}
        s, _, _ = request(base, "POST", "/api/gendb", cookies=member)
        check("POST /api/gendb as member -> 403", s == 403, f"status={s}")
    else:
        print("SKIP  member 403 check (SMOKE_MEMBER_USER not set)")

    # 6. a forged token is rejected
    # B4 demo: one click -> own demo account, owner-only areas closed
    s, h, _ = request(base, "POST", "/login/demo")
    demo = parse_set_cookies(h)
    check("POST /login/demo -> 303 / with ai_token", s == 303 and "ai_token" in demo, f"status={s}")
    if "ai_token" in demo:
        demo = {"ai_token": demo["ai_token"][0]}
        s, _, body = request(base, "GET", "/api/me", cookies=demo)
        check("GET /api/me as demo -> role=demo", s == 200 and '"demo"' in body, f"status={s}")
        for method, path in (("GET", "/api/status"), ("POST", "/api/gendb"), ("GET", "/api/admin/users")):
            s, _, _ = request(base, method, path, cookies=demo)
            check(f"{method} {path} as demo -> 403", s == 403, f"status={s}")

    s, _, _ = request(base, "GET", "/api/me", cookies={"ai_token": "forged.token.value"})
    check("GET /api/me with forged token -> 401", s == 401, f"status={s}")

    return finish(results)


def finish(results):
    passed = sum(results)
    print(f"\n{passed}/{len(results)} checks passed")
    sys.exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    main()
