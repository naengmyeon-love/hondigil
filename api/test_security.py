from django.conf import settings
from django.test import TestCase, override_settings
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from api.views import WeightedScopedRateThrottle
from config.security import verified_client_ip


@override_settings(CORS_ALLOWED_ORIGINS=["https://hondigil.com"])
class SecurityBoundaryTests(TestCase):
    @override_settings(DEBUG=False, PUBLIC_FRONTEND_URL="https://hondigil.com/")
    def test_production_api_origin_does_not_serve_public_frontend(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 301)
        self.assertEqual(response.headers["Location"], "https://hondigil.com/")

    def test_cors_is_limited_to_public_api(self):
        api_response = self.client.get(
            "/api/v1/health/",
            HTTP_ORIGIN="https://hondigil.com",
        )
        admin_response = self.client.get(
            "/admin/login/",
            HTTP_ORIGIN="https://hondigil.com",
        )

        self.assertEqual(api_response.headers.get("Access-Control-Allow-Origin"), "https://hondigil.com")
        self.assertNotIn("Access-Control-Allow-Origin", admin_response.headers)

        noncanonical = self.client.get(
            "/api/v1/health/",
            HTTP_ORIGIN="https://www.hondigil.com",
        )
        self.assertNotIn("Access-Control-Allow-Origin", noncanonical.headers)

    def test_admin_rejects_unsafe_request_from_public_frontend(self):
        response = self.client.post(
            "/admin/login/",
            {"username": "staff", "password": "not-a-password"},
            HTTP_ORIGIN="https://hondigil.com",
        )

        self.assertEqual(response.status_code, 403)

    def test_admin_allows_same_origin_request_to_reach_admin(self):
        response = self.client.post(
            "/admin/login/",
            {"username": "staff", "password": "not-a-password"},
            HTTP_ORIGIN="http://testserver",
        )

        self.assertNotEqual(response.status_code, 403)

    def test_powerful_features_are_restricted(self):
        response = self.client.get("/api/v1/health/")

        self.assertIn("geolocation=(self)", response.headers["Permissions-Policy"])
        self.assertIn("camera=()", response.headers["Permissions-Policy"])

    @override_settings(
        REST_FRAMEWORK={**settings.REST_FRAMEWORK, "NUM_PROXIES": 1},
        TRUSTED_PROXY_COUNT=1,
    )
    def test_throttle_identity_ignores_spoofed_forwarded_prefix(self):
        request = Request(APIRequestFactory().get(
            "/api/v1/analytics/session/",
            HTTP_X_FORWARDED_FOR="198.51.100.11, 203.0.113.25",
            REMOTE_ADDR="10.0.0.9",
        ))

        self.assertEqual(WeightedScopedRateThrottle().get_ident(request), "203.0.113.25")
        self.assertEqual(verified_client_ip(request), "203.0.113.25")
