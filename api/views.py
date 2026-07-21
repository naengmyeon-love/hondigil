"""HTTP views for the versioned Hondigil JSON API."""

from __future__ import annotations

import json
import re
import uuid

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.db.models import Count, Sum
from django.http import Http404
from django.middleware.csrf import get_token
from django.utils import timezone
from rest_framework.authentication import CSRFCheck
from rest_framework.exceptions import ParseError
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView, exception_handler as drf_exception_handler

from .models import Activity, AnonymousProfile, Completion, Course, Event, Restaurant
from .serializers import (
    ActivitySerializer, CompletionSerializer, CourseSerializer, EventInputSerializer,
    LocationVerificationSerializer, NicknameSerializer, PhotoVerificationSerializer,
    ProfileSerializer, RestaurantSerializer, StartActivitySerializer,
)
from .services import (
    ANALYTICS_CONSENT_VERSION, APIError, MAX_EVENT_BYTES, analytics_profile_for_request,
    cancel_photo, complete_activity,
    create_server_event, erase_profile, erase_profile_analytics, erase_profile_data,
    has_analytics_consent, ingest_event, maybe_purge_expired_analytics, owned_activity,
    profile_for_request, start_activity, stop_activity, verify_location, verify_photo,
)


MAX_EVENT_BATCH_SIZE = 20
SAFE_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{8,100}$")


def _first_error(errors) -> str:
    if isinstance(errors, dict):
        for value in errors.values():
            return _first_error(value)
    if isinstance(errors, (list, tuple)) and errors:
        return _first_error(errors[0])
    return str(errors or "요청 값을 확인해 주세요.")


def api_exception_handler(exc, context):
    """Project-wide DRF exception handler configured by ``REST_FRAMEWORK``."""

    if isinstance(exc, APIError):
        return Response(exc.detail, status=exc.status_code)
    response = drf_exception_handler(exc, context)
    if response is None:
        return None
    if isinstance(response.data, dict) and response.data.get("ok") is False:
        return response
    code = "NOT_FOUND" if isinstance(exc, Http404) or response.status_code == 404 else "REQUEST_FAILED"
    if response.status_code == 403:
        code = "FORBIDDEN"
    response.data = {"ok": False, "code": code, "message": _first_error(response.data)}
    return response


def _validated(serializer):
    if not serializer.is_valid():
        raise APIError("VALIDATION_ERROR", _first_error(serializer.errors), 400)
    return serializer.validated_data


class HondigilAPIView(APIView):
    """Return the stable API error envelope for DRF and Django exceptions."""

    authentication_classes = ()
    permission_classes = ()

    def handle_exception(self, exc):
        if isinstance(exc, APIError):
            return Response(exc.detail, status=exc.status_code)
        response = super().handle_exception(exc)
        if isinstance(response.data, dict) and response.data.get("ok") is False:
            return response
        code = "NOT_FOUND" if isinstance(exc, Http404) or response.status_code == 404 else "REQUEST_FAILED"
        if response.status_code == 403:
            code = "FORBIDDEN"
        response.data = {
            "ok": False,
            "code": code,
            "message": _first_error(response.data),
        }
        return response


class CsrfProtectedAPIView(HondigilAPIView):
    """Enforce CSRF even though DRF treats anonymous sessions as unauthenticated."""

    parser_classes = (JSONParser,)

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.method not in {"GET", "HEAD", "OPTIONS", "TRACE"}:
            check = CSRFCheck(lambda req: None)
            check.process_request(request)
            reason = check.process_view(request, None, (), {})
            if reason:
                raise APIError("CSRF_FAILED", "CSRF 쿠키와 X-CSRFToken 헤더를 확인해 주세요.", 403)


class LimitedJSONParser(JSONParser):
    """Parse JSON once while enforcing the event collector's actual byte limit."""

    def parse(self, stream, media_type=None, parser_context=None):
        raw = stream.read(MAX_EVENT_BYTES + 1)
        if len(raw) > MAX_EVENT_BYTES:
            raise APIError("PAYLOAD_TOO_LARGE", "요청 데이터가 너무 큽니다.", 413)
        encoding = (parser_context or {}).get("encoding") or "utf-8"
        try:
            return json.loads(raw.decode(encoding))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ParseError("올바른 JSON 값을 보내 주세요.") from exc


class WeightedScopedRateThrottle(ScopedRateThrottle):
    """Apply the configured rate to event count, per IP and per profile."""

    cache = cache

    def allow_request(self, request, view):
        self.scope = getattr(view, "throttle_scope", None)
        if not self.scope:
            return True
        self.rate = self.get_rate()
        if self.rate is None:
            return True
        self.num_requests, self.duration = self.parse_rate(self.rate)
        self.now = self.timer()
        weight_getter = getattr(view, "get_throttle_weight", None)
        weight = weight_getter(request) if weight_getter else 1
        weight = max(1, min(int(weight), MAX_EVENT_BATCH_SIZE + 1))

        ident = self.get_ident(request)
        keys = [f"throttle_{self.scope}_ip_{ident}"]
        profile_id = (
            request.session.get("analytics_profile_id")
            or request.session.get("anonymous_profile_id")
        )
        if profile_id:
            keys.append(f"throttle_{self.scope}_profile_{profile_id}")

        histories = []
        for key in keys:
            history = self.cache.get(key, [])
            while history and history[-1] <= self.now - self.duration:
                history.pop()
            histories.append((key, history))
            if len(history) + weight > self.num_requests:
                self.history = history
                return False

        for key, history in histories:
            history[0:0] = [self.now] * weight
            self.cache.set(key, history, self.duration)
        self.history = histories[0][1]
        return True


class WeightedWriteRateThrottle(WeightedScopedRateThrottle):
    """A separate limiter for state-changing API operations."""

    def allow_request(self, request, view):
        if request.method in {"GET", "HEAD", "OPTIONS", "TRACE"}:
            return True
        return super().allow_request(request, view)

    def get_rate(self):
        return str(getattr(settings, "API_WRITE_THROTTLE_RATE", "120/hour"))


class BootstrapView(HondigilAPIView):
    def get(self, request):
        csrf_token = get_token(request)
        profile = profile_for_request(request, required=False)
        analytics_profile = analytics_profile_for_request(request, required=False)
        courses = Course.objects.filter(active=True)
        restaurants = Restaurant.objects.filter(active=True).prefetch_related("courses")
        activity = None
        completions = Completion.objects.none()
        if profile:
            activity = Activity.objects.select_related("course").filter(
                profile=profile, status=Activity.Status.ACTIVE,
            ).first()
            completions = Completion.objects.select_related("activity", "course").filter(profile=profile)[:100]
        profile_data = ProfileSerializer(profile).data if profile else None
        activity_data = ActivitySerializer(activity).data if activity else None
        completion_data = CompletionSerializer(completions, many=True).data
        return Response({
            "ok": True, "schemaVersion": 1, "csrfToken": csrf_token,
            "authenticated": profile is not None, "user": profile_data, "profile": profile_data,
            "analyticsAuthenticated": analytics_profile is not None,
            "courses": CourseSerializer(courses, many=True).data,
            "restaurants": RestaurantSerializer(restaurants, many=True).data,
            "activeActivity": activity_data, "active": activity_data,
            "completions": completion_data, "records": completion_data,
            "serverTime": timezone.now().isoformat(),
            "analyticsConsentEpoch": (
                str(analytics_profile.analytics_consent_epoch)
                if analytics_profile and has_analytics_consent(analytics_profile)
                else None
            ),
        })


class AnalyticsSessionView(CsrfProtectedAPIView):
    """Create or refresh a blank, server-owned analytics profile."""

    parser_classes = (LimitedJSONParser,)
    throttle_classes = (WeightedScopedRateThrottle,)
    throttle_scope = "event_ingest"

    @transaction.atomic
    def post(self, request):
        if request.data not in ({}, None):
            raise APIError("VALIDATION_ERROR", "이 요청에는 사용자 정보를 보낼 수 없습니다.", 400)
        profile = analytics_profile_for_request(request, required=False)
        created = profile is None
        now = timezone.now()
        if created:
            profile = AnonymousProfile.objects.create(
                nickname="",
                last_seen_at=now,
                analytics_consent_version=ANALYTICS_CONSENT_VERSION,
                analytics_consent_granted_at=now,
                analytics_consent_epoch=uuid.uuid4(),
            )
            request.session["analytics_profile_id"] = str(profile.pk)
            request.session.cycle_key()
        else:
            profile = AnonymousProfile.objects.select_for_update().get(pk=profile.pk)
            profile.last_seen_at = now
            update_fields = ["last_seen_at", "updated_at"]
            if (
                profile.analytics_consent_version != ANALYTICS_CONSENT_VERSION
                or profile.analytics_consent_granted_at is None
            ):
                profile.analytics_consent_version = ANALYTICS_CONSENT_VERSION
                profile.analytics_consent_granted_at = now
                profile.analytics_consent_epoch = uuid.uuid4()
                update_fields.extend((
                    "analytics_consent_version", "analytics_consent_granted_at",
                    "analytics_consent_epoch",
                ))
            elif profile.analytics_consent_epoch is None:
                profile.analytics_consent_epoch = uuid.uuid4()
                update_fields.append("analytics_consent_epoch")
            profile.save(update_fields=update_fields)
        create_server_event(profile, Event.EventType.USER_VISITED, {"result": "success"})
        maybe_purge_expired_analytics()
        return Response({
            "ok": True,
            "created": created,
            "serverTime": now.isoformat(),
            "consentEpoch": str(profile.analytics_consent_epoch),
        }, status=201 if created else 200)


class SessionView(CsrfProtectedAPIView):
    throttle_classes = (WeightedWriteRateThrottle,)
    throttle_scope = "api_write"

    @transaction.atomic
    def post(self, request):
        values = _validated(NicknameSerializer(data=request.data))
        profile = profile_for_request(request, required=False)
        created = profile is None
        now = timezone.now()
        if created:
            profile = AnonymousProfile.objects.create(nickname=values["nickname"], last_seen_at=now)
        else:
            profile.nickname = values["nickname"]
            profile.last_seen_at = now
            profile.save(update_fields=("nickname", "last_seen_at", "updated_at"))
        request.session["anonymous_profile_id"] = str(profile.pk)
        request.session.cycle_key()
        if created:
            create_server_event(profile, Event.EventType.USER_REGISTERED, {"result": "success"})
        create_server_event(profile, Event.EventType.USER_VISITED, {"result": "success"})
        return Response({"ok": True, "user": ProfileSerializer(profile).data}, status=201 if created else 200)


class MeView(CsrfProtectedAPIView):
    throttle_classes = (WeightedWriteRateThrottle,)
    throttle_scope = "api_write"

    def get(self, request):
        profile = profile_for_request(request)
        return Response({"ok": True, "user": ProfileSerializer(profile).data})

    def patch(self, request):
        profile = profile_for_request(request)
        values = _validated(NicknameSerializer(data=request.data))
        profile.nickname = values["nickname"]
        profile.last_seen_at = timezone.now()
        profile.save(update_fields=("nickname", "last_seen_at", "updated_at"))
        return Response({"ok": True, "user": ProfileSerializer(profile).data})

    def delete(self, request):
        erase_profile(profile_for_request(request), request)
        return Response(status=204)


class MeNicknameView(CsrfProtectedAPIView):
    throttle_classes = (WeightedWriteRateThrottle,)
    throttle_scope = "api_write"

    def delete(self, request):
        profile = profile_for_request(request)
        profile.nickname = ""
        profile.save(update_fields=("nickname", "updated_at"))
        return Response({"ok": True, "user": ProfileSerializer(profile).data})


class MeDataView(CsrfProtectedAPIView):
    throttle_classes = (WeightedWriteRateThrottle,)
    throttle_scope = "api_write"

    def delete(self, request):
        erase_profile_data(profile_for_request(request))
        return Response(status=204)


class AnalyticsDataView(CsrfProtectedAPIView):
    throttle_classes = (WeightedWriteRateThrottle,)
    throttle_scope = "api_write"

    def delete(self, request):
        raw_withdraw = request.query_params.get("withdraw", "0")
        if raw_withdraw not in {"0", "1"}:
            raise APIError("VALIDATION_ERROR", "withdraw는 0 또는 1이어야 합니다.", 400)
        withdraw = raw_withdraw == "1"
        deleted, consent_epoch = erase_profile_analytics(
            analytics_profile_for_request(request),
            withdraw=withdraw,
        )
        return Response({
            "ok": True,
            "deletedCount": deleted,
            "withdrawn": withdraw,
            "consentEpoch": str(consent_epoch) if consent_epoch else None,
        })


class CourseListView(HondigilAPIView):
    def get(self, request):
        queryset = Course.objects.filter(active=True)
        course_type = request.query_params.get("type")
        difficulty = request.query_params.get("difficulty")
        if course_type:
            if course_type not in Course.Type.values:
                raise APIError("INVALID_FILTER", "type 필터를 확인해 주세요.", 400)
            queryset = queryset.filter(type=course_type)
        if difficulty:
            queryset = queryset.filter(difficulty=difficulty)
        distance_name = request.query_params.get("distance")
        if distance_name == "short":
            queryset = queryset.filter(distance__lt=5)
        elif distance_name == "medium":
            queryset = queryset.filter(distance__gte=5, distance__lt=8)
        elif distance_name == "long":
            queryset = queryset.filter(distance__gte=8)
        elif distance_name not in (None, "", "all"):
            raise APIError("INVALID_FILTER", "distance 필터를 확인해 주세요.", 400)
        for key, lookup in (("distanceMin", "distance__gte"), ("distanceMax", "distance__lte")):
            raw = request.query_params.get(key)
            if raw not in (None, ""):
                try:
                    value = float(raw)
                except ValueError as exc:
                    raise APIError("INVALID_FILTER", f"{key} 필터를 확인해 주세요.", 400) from exc
                queryset = queryset.filter(**{lookup: value})
        return Response({"ok": True, "courses": CourseSerializer(queryset, many=True).data})


class CourseDetailView(HondigilAPIView):
    def get(self, request, course_id):
        course = Course.objects.filter(pk=course_id, active=True).first()
        if course is None:
            raise APIError("COURSE_NOT_FOUND", "코스를 찾을 수 없습니다.", 404)
        return Response({"ok": True, "course": CourseSerializer(course).data})


class RestaurantListView(HondigilAPIView):
    def get(self, request):
        queryset = Restaurant.objects.filter(active=True).prefetch_related("courses")
        course_id = request.query_params.get("courseId")
        if course_id:
            queryset = queryset.filter(courses__id=course_id, courses__active=True)
        return Response({"ok": True, "restaurants": RestaurantSerializer(queryset.distinct(), many=True).data})


class ActivityListView(CsrfProtectedAPIView):
    throttle_classes = (WeightedWriteRateThrottle,)
    throttle_scope = "api_write"

    def post(self, request):
        profile = profile_for_request(request)
        values = _validated(StartActivitySerializer(data=request.data))
        course = Course.objects.filter(pk=values["courseId"], active=True).first()
        if course is None:
            raise APIError("COURSE_NOT_FOUND", "코스를 찾을 수 없습니다.", 404)
        activity = start_activity(profile, course)
        return Response({"ok": True, "activity": ActivitySerializer(activity).data}, status=201)


class ActiveActivityView(HondigilAPIView):
    def get(self, request):
        profile = profile_for_request(request)
        activity = Activity.objects.select_related("course").filter(
            profile=profile, status=Activity.Status.ACTIVE,
        ).first()
        return Response({"ok": True, "activity": ActivitySerializer(activity).data if activity else None})


class ActivityDetailView(CsrfProtectedAPIView):
    throttle_classes = (WeightedWriteRateThrottle,)
    throttle_scope = "api_write"

    def get(self, request, activity_id):
        activity = owned_activity(profile_for_request(request), activity_id)
        return Response({"ok": True, "activity": ActivitySerializer(activity).data})

    def delete(self, request, activity_id):
        stop_activity(profile_for_request(request), activity_id)
        return Response(status=204)


class StopActivityView(CsrfProtectedAPIView):
    throttle_classes = (WeightedWriteRateThrottle,)
    throttle_scope = "api_write"

    def post(self, request, activity_id):
        activity = stop_activity(profile_for_request(request), activity_id)
        return Response({"ok": True, "activity": ActivitySerializer(activity).data})


class LocationVerificationView(CsrfProtectedAPIView):
    throttle_classes = (WeightedWriteRateThrottle,)
    throttle_scope = "api_write"

    def post(self, request, activity_id):
        values = _validated(LocationVerificationSerializer(data=request.data))
        activity, attempt, verified, duplicate = verify_location(
            profile_for_request(request),
            activity_id,
            values,
            analytics_profile=analytics_profile_for_request(request, required=False),
        )
        return Response({
            "ok": True, "verified": verified, "duplicate": duplicate,
            "target": values["target"], "distanceM": round(attempt.distance_m or 0),
            "effectiveRadiusM": round(attempt.effective_radius_m or 0),
            "activity": ActivitySerializer(activity).data,
        })


class PhotoVerificationView(CsrfProtectedAPIView):
    parser_classes = (JSONParser,)
    throttle_classes = (WeightedWriteRateThrottle,)
    throttle_scope = "api_write"

    def post(self, request, activity_id):
        if request.FILES or any(key in request.data for key in ("photo", "photoBase64", "imageBase64", "dataUrl")):
            raise APIError("PHOTO_CONTENT_REJECTED", "사진 원본은 서버로 전송하지 않습니다.", 400)
        values = _validated(PhotoVerificationSerializer(data=request.data))
        activity, _attempt, duplicate = verify_photo(profile_for_request(request), activity_id, values)
        return Response({
            "ok": True, "verified": True, "duplicate": duplicate,
            "activity": ActivitySerializer(activity).data,
        })

    def delete(self, request, activity_id):
        activity = cancel_photo(profile_for_request(request), activity_id)
        return Response({"ok": True, "activity": ActivitySerializer(activity).data})


class CompleteActivityView(CsrfProtectedAPIView):
    throttle_classes = (WeightedWriteRateThrottle,)
    throttle_scope = "api_write"

    def post(self, request, activity_id):
        completion, duplicate = complete_activity(profile_for_request(request), activity_id)
        return Response({
            "ok": True, "duplicate": duplicate,
            "completion": CompletionSerializer(completion).data,
            "record": CompletionSerializer(completion).data,
        }, status=200 if duplicate else 201)


class CompletionListView(CsrfProtectedAPIView):
    throttle_classes = (WeightedWriteRateThrottle,)
    throttle_scope = "api_write"

    def get(self, request):
        profile = profile_for_request(request)
        queryset = Completion.objects.select_related("activity", "course").filter(profile=profile)
        return Response({"ok": True, "completions": CompletionSerializer(queryset, many=True).data})

    @transaction.atomic
    def delete(self, request):
        profile = profile_for_request(request)
        count = Completion.objects.filter(profile=profile).count()
        Completion.objects.filter(profile=profile).delete()
        Activity.objects.filter(profile=profile, status=Activity.Status.COMPLETED).delete()
        return Response({"ok": True, "deletedCount": count})


class CompletionDetailView(HondigilAPIView):
    def get(self, request, completion_id):
        profile = profile_for_request(request)
        completion = Completion.objects.select_related("activity", "course").filter(
            pk=completion_id, profile=profile,
        ).first()
        if completion is None:
            raise APIError("COMPLETION_NOT_FOUND", "완주 기록을 찾을 수 없습니다.", 404)
        return Response({"ok": True, "completion": CompletionSerializer(completion).data})


class MeSummaryView(HondigilAPIView):
    def get(self, request):
        profile = profile_for_request(request)
        queryset = Completion.objects.filter(profile=profile)
        totals = queryset.aggregate(completedCount=Count("id"), totalDistance=Sum("distance"))
        course_counts = list(queryset.values("course_id", "course_name").annotate(count=Count("id")))
        return Response({
            "ok": True, "completedCount": totals["completedCount"],
            "totalDistance": float(totals["totalDistance"] or 0),
            "courseCounts": [
                {"courseId": row["course_id"], "courseName": row["course_name"], "count": row["count"]}
                for row in course_counts
            ],
            "recentCompletions": CompletionSerializer(
                queryset.select_related("activity", "course")[:20], many=True,
            ).data,
        })


class EventView(CsrfProtectedAPIView):
    parser_classes = (LimitedJSONParser,)
    throttle_classes = (WeightedScopedRateThrottle,)
    throttle_scope = "event_ingest"

    def post(self, request):
        profile = analytics_profile_for_request(request)
        if not has_analytics_consent(profile):
            raise APIError("ANALYTICS_CONSENT_REQUIRED", "분석 데이터 수집 동의가 필요합니다.", 403)
        values = _validated(EventInputSerializer(data=request.data))
        event, duplicate = ingest_event(profile, values)
        maybe_purge_expired_analytics()
        return Response({
            "ok": True, "accepted": True, "duplicate": duplicate,
            "requestId": event.request_id, "serverTime": timezone.now().isoformat(),
        })


class EventBatchView(CsrfProtectedAPIView):
    parser_classes = (LimitedJSONParser,)
    throttle_classes = (WeightedScopedRateThrottle,)
    throttle_scope = "event_ingest"

    def get_throttle_weight(self, request) -> int:
        payload = request.data
        if isinstance(payload, dict) and isinstance(payload.get("events"), list):
            return len(payload["events"])
        return 1

    def post(self, request):
        profile = analytics_profile_for_request(request)
        if not has_analytics_consent(profile):
            raise APIError("ANALYTICS_CONSENT_REQUIRED", "분석 데이터 수집 동의가 필요합니다.", 403)
        if not isinstance(request.data, dict) or set(request.data) != {"events"}:
            raise APIError("VALIDATION_ERROR", "events 배열만 보내 주세요.", 400)
        payloads = request.data["events"]
        if not isinstance(payloads, list) or not payloads:
            raise APIError("VALIDATION_ERROR", "events는 비어 있지 않은 배열이어야 합니다.", 400)
        if len(payloads) > MAX_EVENT_BATCH_SIZE:
            raise APIError(
                "BATCH_TOO_LARGE",
                f"한 번에 최대 {MAX_EVENT_BATCH_SIZE}개의 이벤트를 보낼 수 있습니다.",
                413,
            )

        results = []
        counts = {"accepted": 0, "duplicate": 0, "rejected": 0}
        for index, payload in enumerate(payloads):
            request_id = ""
            if isinstance(payload, dict):
                candidate = payload.get("requestId")
                if isinstance(candidate, str) and SAFE_REQUEST_ID_RE.fullmatch(candidate):
                    request_id = candidate
            serializer = EventInputSerializer(data=payload)
            if not serializer.is_valid():
                counts["rejected"] += 1
                results.append({
                    "index": index,
                    "requestId": request_id,
                    "status": "rejected",
                    "code": "VALIDATION_ERROR",
                    "message": _first_error(serializer.errors),
                })
                continue
            try:
                event, duplicate = ingest_event(profile, serializer.validated_data)
            except APIError as exc:
                counts["rejected"] += 1
                detail = exc.detail if isinstance(exc.detail, dict) else {}
                results.append({
                    "index": index,
                    "requestId": request_id,
                    "status": "rejected",
                    "code": str(detail.get("code", "EVENT_REJECTED")),
                    "message": str(detail.get("message", "이벤트를 저장할 수 없습니다.")),
                })
                continue

            status_name = "duplicate" if duplicate else "accepted"
            counts[status_name] += 1
            results.append({
                "index": index,
                "requestId": event.request_id,
                "status": status_name,
            })

        maybe_purge_expired_analytics()
        return Response({
            "ok": True,
            "acceptedCount": counts["accepted"],
            "duplicateCount": counts["duplicate"],
            "rejectedCount": counts["rejected"],
            "results": results,
            "serverTime": timezone.now().isoformat(),
        })


class EventHealthView(HondigilAPIView):
    def get(self, request):
        return Response({
            "ok": True, "service": "hondigil-event-collector", "schemaVersion": 1,
            "serverTime": timezone.now().isoformat(),
        })


class HealthView(HondigilAPIView):
    def get(self, request):
        return Response({"ok": True, "service": "hondigil-api", "serverTime": timezone.now().isoformat()})
