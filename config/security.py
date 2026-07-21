"""Small response-header hardening that is safe for the API and Django admin."""

from __future__ import annotations

import hashlib
import ipaddress
from urllib.parse import urlsplit

from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse, HttpResponseForbidden


def verified_client_ip(request) -> str:
    """Use only the configured, right-most trusted proxy hop for rate limits."""

    remote = str(request.META.get("REMOTE_ADDR", "unknown")).strip()
    proxy_count = int(getattr(settings, "TRUSTED_PROXY_COUNT", 0))
    forwarded = [part.strip() for part in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if part.strip()]
    candidate = forwarded[-proxy_count] if proxy_count and len(forwarded) >= proxy_count else remote
    try:
        return ipaddress.ip_address(candidate).compressed
    except ValueError:
        try:
            return ipaddress.ip_address(remote).compressed
        except ValueError:
            return "unknown"


class AdminOriginGuardMiddleware:
    """Require unsafe admin requests to originate from the admin's own host.

    The public frontend is a trusted CSRF origin for the versioned API. Without
    this additional boundary, JavaScript running there could reuse a staff
    browser's API-host cookies against Django admin.
    """

    SAFE_METHODS = {"GET", "HEAD", "OPTIONS", "TRACE"}

    def __init__(self, get_response):
        self.get_response = get_response

    @staticmethod
    def _same_origin(candidate: str, request) -> bool:
        try:
            parsed = urlsplit(candidate)
        except ValueError:
            return False
        return (
            parsed.scheme == request.scheme
            and parsed.netloc.lower() == request.get_host().lower()
        )

    def __call__(self, request):
        is_admin = request.path.startswith("/admin/")
        login_key = ""
        if is_admin and request.method not in self.SAFE_METHODS:
            origin = request.headers.get("Origin", "")
            referer = request.headers.get("Referer", "")
            candidate = origin or referer
            if not candidate or not self._same_origin(candidate, request):
                return HttpResponseForbidden("관리자 요청의 출처를 확인할 수 없습니다.")
            if request.path.rstrip("/") == "/admin/login":
                remote = verified_client_ip(request)
                digest = hashlib.sha256(remote.encode("utf-8")).hexdigest()[:24]
                login_key = f"admin-login:{digest}"
                if cache.add(login_key, 1, timeout=settings.ADMIN_LOGIN_THROTTLE_WINDOW):
                    attempts = 1
                else:
                    try:
                        attempts = cache.incr(login_key)
                    except ValueError:
                        cache.set(login_key, 1, timeout=settings.ADMIN_LOGIN_THROTTLE_WINDOW)
                        attempts = 1
                if attempts > settings.ADMIN_LOGIN_THROTTLE_LIMIT:
                    response = HttpResponse("로그인 시도가 너무 많습니다.", status=429)
                    response.headers["Retry-After"] = str(settings.ADMIN_LOGIN_THROTTLE_WINDOW)
                    return response
        response = self.get_response(request)
        if (
            is_admin
            and getattr(request, "user", None)
            and request.user.is_authenticated
            and request.user.is_staff
        ):
            request.session.set_expiry(settings.ADMIN_SESSION_AGE)
            if login_key:
                cache.delete(login_key)
        return response


class PermissionsPolicyMiddleware:
    """Deny powerful browser features except first-party geolocation."""

    POLICY = (
        "accelerometer=(), camera=(), geolocation=(self), gyroscope=(), "
        "magnetometer=(), microphone=(), payment=(), usb=()"
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.headers.setdefault("Permissions-Policy", self.POLICY)
        response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        return response
