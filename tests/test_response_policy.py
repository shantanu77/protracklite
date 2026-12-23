import asyncio
import unittest
from http.cookies import SimpleCookie
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from starlette.requests import Request

from app.main import (
    api_logout,
    api_refresh,
    app,
    auth_cookie_options,
    http_exception_handler,
    issue_auth_cookies,
    settings,
)
from app.models import User
from app.security import create_refresh_token


class SessionPolicyTests(unittest.TestCase):
    def assert_policy(self, response, names, *, expired=False):
        cookies = SimpleCookie()
        for value in response.headers.getlist("set-cookie"):
            cookies.load(value)
        self.assertEqual(set(cookies), names)
        for cookie in cookies.values():
            self.assertTrue(cookie["secure"])
            self.assertTrue(cookie["httponly"])
            self.assertEqual(cookie["samesite"], "lax")
            self.assertEqual(cookie["path"], "/")
            self.assertEqual(cookie["domain"], "")
            self.assertEqual(int(cookie["max-age"]) == 0, expired)

    def test_cookie_lifecycle(self):
        with patch.object(settings, "allow_http_dev_cookies", False):
            response = JSONResponse({})
            issue_auth_cookies(response, User(id=1), "example")
            both = {"access_token", "refresh_token"}
            self.assert_policy(response, both)
            token = create_refresh_token("1:example")
            request = Request({
                "type": "http", "method": "GET", "path": "/example/dashboard",
                "scheme": "https", "query_string": b"",
                "headers": [(b"accept", b"text/html"), (b"cookie", f"refresh_token={token}".encode())],
            })
            self.assert_policy(api_refresh(request), {"access_token"})
            renewed = asyncio.run(http_exception_handler(request, HTTPException(401, "Authentication required")))
            self.assert_policy(renewed, {"access_token"})
            self.assert_policy(api_logout(), both, expired=True)

    def test_http_exception_requires_explicit_development_mode(self):
        with patch.object(settings, "allow_http_dev_cookies", True):
            with patch.object(settings, "app_env", "development"):
                self.assertFalse(auth_cookie_options()["secure"])
            with patch.object(settings, "app_env", "production"):
                self.assertTrue(auth_cookie_options()["secure"])

    def test_browser_headers_and_cache_boundary(self):
        # No lifespan events or production connections. These routes need no database.
        client = TestClient(app, base_url="https://example.test")
        self.addCleanup(client.close)
        with patch.object(settings, "allow_http_dev_cookies", False):
            logout = client.post("/api/v1/auth/logout")
            self.assertEqual(logout.status_code, 200)
            self.assertEqual(logout.headers["cache-control"], "private, no-store")
            self.assertEqual(len(logout.headers.get_list("set-cookie")), 2)
            self.assertTrue(all("Secure" in value for value in logout.headers.get_list("set-cookie")))
        for path in ("/static/styles.css", "/user-content/missing-test", "/missing-test"):
            with self.subTest(path=path):
                response = client.get(path, follow_redirects=False)
                self.assertEqual(response.headers["x-content-type-options"], "nosniff")
                self.assertEqual(response.headers["referrer-policy"], "strict-origin-when-cross-origin")
                self.assertIn("frame-ancestors 'self'", response.headers["content-security-policy"])
                if path.startswith("/static/"):
                    self.assertEqual(response.status_code, 200)
                    self.assertNotIn("no-store", response.headers.get("cache-control", ""))
                else:
                    self.assertEqual(response.headers["cache-control"], "private, no-store")
