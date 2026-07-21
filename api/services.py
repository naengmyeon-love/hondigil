"""Transactional domain services for the Hondigil API."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import math
import re
import uuid
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import APIException

from .models import (
    Activity, AnonymousProfile, Completion, Course, Event, Restaurant,
    VerificationAttempt,
)


GPS_RADIUS_METERS = 300.0
ANALYTICS_CONSENT_VERSION = 1
logger = logging.getLogger(__name__)
MAX_EVENT_BYTES = 64 * 1024
MAX_EVENT_DATA_BYTES = 12 * 1024
MAX_EVENT_DEPTH = 6
MAX_EVENT_ITEMS = 300
SENSITIVE_KEY_RE = re.compile(
    r"(?:password|passwd|secret|token|authorization|cookie|photo.?base64|image.?base64|data.?url|file.?data|latitude|longitude|coordinates?|geolocation|position|target.?lat|target.?lng)",
    re.IGNORECASE,
)
CLIENT_EVENT_TYPES = {
    Event.EventType.PAGE_VIEWED,
    Event.EventType.COURSE_VIEWED,
    Event.EventType.COURSE_FLOW_STARTED,
    Event.EventType.COURSE_FLOW_COMPLETED,
    Event.EventType.RESTAURANT_IMPRESSION,
    Event.EventType.RESTAURANT_CLICKED,
    Event.EventType.DIRECTIONS_CLICKED,
    Event.EventType.GEOLOCATION_RESULT,
    Event.EventType.ANALYTICS_DELIVERY_REPORT,
}
COURSE_REQUIRED_EVENTS = {
    Event.EventType.COURSE_VIEWED,
    Event.EventType.COURSE_FLOW_STARTED,
    Event.EventType.COURSE_FLOW_COMPLETED,
    Event.EventType.GEOLOCATION_RESULT,
}
RESTAURANT_REQUIRED_EVENTS = {
    Event.EventType.RESTAURANT_IMPRESSION,
    Event.EventType.RESTAURANT_CLICKED,
    Event.EventType.DIRECTIONS_CLICKED,
}


class APIError(APIException):
    def __init__(self, code: str, message: str, status_code: int = 400):
        self.status_code = status_code
        self.detail = {"ok": False, "code": code, "message": message}


def has_analytics_consent(profile: AnonymousProfile) -> bool:
    return (
        profile.analytics_consent_version == ANALYTICS_CONSENT_VERSION
        and profile.analytics_consent_granted_at is not None
        and profile.analytics_consent_epoch is not None
    )


def profile_for_request(request, *, required: bool = True) -> AnonymousProfile | None:
    profile_id = request.session.get("anonymous_profile_id")
    profile = AnonymousProfile.objects.filter(pk=profile_id).first() if profile_id else None
    if required and profile is None:
        raise APIError("PROFILE_REQUIRED", "먼저 닉네임을 등록해 주세요.", 401)
    return profile


def analytics_profile_for_request(
    request, *, required: bool = True
) -> AnonymousProfile | None:
    """Return the blank analytics-only subject stored under a separate session key."""

    profile_id = request.session.get("analytics_profile_id")
    profile = AnonymousProfile.objects.filter(pk=profile_id, nickname="").first() if profile_id else None
    if required and profile is None:
        raise APIError("ANALYTICS_PROFILE_REQUIRED", "분석 동의 세션을 먼저 연결해 주세요.", 401)
    return profile


def owned_activity(profile: AnonymousProfile, activity_id, *, lock: bool = False) -> Activity:
    queryset = Activity.objects.select_related("course")
    if lock:
        queryset = queryset.select_for_update()
    activity = queryset.filter(pk=activity_id, profile=profile).first()
    if activity is None:
        raise APIError("ACTIVITY_NOT_FOUND", "활동을 찾을 수 없습니다.", 404)
    return activity


def create_server_event(
    profile: AnonymousProfile,
    event_type: str,
    data: dict[str, Any],
    *,
    course: Course | None = None,
    restaurant: Restaurant | None = None,
    activity_id: str = "",
) -> Event | None:
    with transaction.atomic():
        locked_profile = AnonymousProfile.objects.select_for_update().get(pk=profile.pk)
        if not has_analytics_consent(locked_profile):
            return None
        now = timezone.now()
        return Event.objects.create(
            request_id=f"srv_{uuid.uuid4()}", schema_version=1, event_type=event_type,
            profile=locked_profile, anonymous_id=locked_profile.anonymous_id, nickname="",
            activity_id=activity_id,
            occurred_at=now, data=data, course=course, restaurant=restaurant,
            source=Event.Source.SERVER,
        )


@transaction.atomic
def start_activity(profile: AnonymousProfile, course: Course) -> Activity:
    AnonymousProfile.objects.select_for_update().get(pk=profile.pk)
    if Activity.objects.filter(profile=profile, status=Activity.Status.ACTIVE).exists():
        raise APIError("ACTIVE_ACTIVITY_EXISTS", "이미 진행 중인 코스가 있습니다.", 409)
    activity = Activity.objects.create(profile=profile, course=course)
    create_server_event(
        profile, Event.EventType.COURSE_STARTED,
        {"courseId": course.id, "activityId": str(activity.id), "result": "success"},
        course=course, activity_id=str(activity.id),
    )
    return activity


@transaction.atomic
def stop_activity(profile: AnonymousProfile, activity_id) -> Activity:
    activity = owned_activity(profile, activity_id, lock=True)
    if activity.status == Activity.Status.COMPLETED:
        raise APIError("ACTIVITY_ALREADY_COMPLETED", "완주한 활동은 중단할 수 없습니다.", 409)
    if activity.status == Activity.Status.ACTIVE:
        activity.status = Activity.Status.STOPPED
        activity.stopped_at = timezone.now()
        activity.save(update_fields=("status", "stopped_at", "updated_at"))
    return activity


def haversine_meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    radius = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    value = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    value = min(1.0, max(0.0, value))
    return radius * 2 * math.atan2(math.sqrt(value), math.sqrt(1 - value))


def accuracy_bucket(accuracy_m: float) -> str:
    """Return a coarse analytics bucket without retaining precise GPS metadata."""

    if accuracy_m < 25:
        return "under_25m"
    if accuracy_m < 50:
        return "25_to_50m"
    if accuracy_m < 100:
        return "50_to_100m"
    return "over_100m"


def _verification_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        canonical.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


@transaction.atomic
def verify_location(
    profile: AnonymousProfile,
    activity_id,
    values: dict[str, Any],
    *,
    analytics_profile: AnonymousProfile | None = None,
):
    if analytics_profile is not None:
        # Lock consent before the product Activity row. Full-profile erasure
        # uses the same order, so an in-flight verification cannot recreate an
        # analytics Event after the user deletes the profile.
        analytics_profile = AnonymousProfile.objects.select_for_update().filter(
            pk=analytics_profile.pk,
            nickname="",
        ).first()
    activity = owned_activity(profile, activity_id, lock=True)
    if activity.status != Activity.Status.ACTIVE:
        raise APIError("ACTIVITY_NOT_ACTIVE", "진행 중인 활동만 인증할 수 있습니다.", 409)
    target = values["target"]
    if target == "finish" and not (activity.start_verified_at and activity.photo_verified_at):
        raise APIError("VERIFICATION_ORDER_INVALID", "출발과 사진 인증을 먼저 완료해 주세요.", 409)
    latitude = float(values["latitude"])
    longitude = float(values["longitude"])
    accuracy_m = float(values["accuracyM"])
    if (
        not math.isfinite(latitude)
        or not -90 <= latitude <= 90
        or not math.isfinite(longitude)
        or not -180 <= longitude <= 180
        or not math.isfinite(accuracy_m)
        or not 0 <= accuracy_m <= 100_000
    ):
        raise APIError("INVALID_LOCATION", "올바른 위치 정확도 값을 보내 주세요.", 400)
    kind = VerificationAttempt.Kind.START_LOCATION if target == "start" else VerificationAttempt.Kind.FINISH_LOCATION
    request_id = values.get("requestId") or f"verify_{uuid.uuid4()}"
    payload_hash = _verification_hash({
        "activityId": str(activity.id),
        "kind": kind,
    })
    target_lat = activity.course.start_lat if target == "start" else activity.course.end_lat
    target_lng = activity.course.start_lng if target == "start" else activity.course.end_lng
    distance = haversine_meters(latitude, longitude, target_lat, target_lng)
    base_radius = float(getattr(settings, "GPS_RADIUS_METERS", GPS_RADIUS_METERS))
    if not math.isfinite(base_radius) or not 0 < base_radius <= 5_000:
        raise APIError(
            "LOCATION_SERVICE_UNAVAILABLE",
            "위치 인증 설정을 확인할 수 없습니다.",
            503,
        )
    effective_radius = base_radius + min(accuracy_m, 100.0)
    verified = distance <= effective_radius
    expected_result = (
        VerificationAttempt.Result.SUCCESS if verified else VerificationAttempt.Result.FAILURE
    )
    previous = VerificationAttempt.objects.filter(request_id=request_id).first()
    if previous:
        if (
            previous.activity_id != activity.id
            or previous.kind != kind
            or previous.result != expected_result
            or not previous.payload_hash
            or not hmac.compare_digest(previous.payload_hash, payload_hash)
        ):
            raise APIError("REQUEST_ID_CONFLICT", "이미 다른 인증에 사용된 requestId입니다.", 409)
        previous.distance_m = distance
        previous.effective_radius_m = effective_radius
        return activity, previous, previous.result == VerificationAttempt.Result.SUCCESS, True

    attempt = VerificationAttempt.objects.create(
        activity=activity, request_id=request_id, payload_hash=payload_hash, kind=kind,
        result=expected_result,
        # Coordinates are used for this calculation only and are deliberately discarded.
        lat=None, lng=None, accuracy_m=None,
        distance_m=None, effective_radius_m=None,
        target_lat=None, target_lng=None,
    )
    attempt.distance_m = distance
    attempt.effective_radius_m = effective_radius
    if verified:
        field = "start_verified_at" if target == "start" else "finish_verified_at"
        if getattr(activity, field) is None:
            setattr(activity, field, timezone.now())
            activity.save(update_fields=(field, "updated_at"))
    event_data = {
        "courseId": activity.course_id,
        "target": target,
        "result": "success" if verified else "failure",
        "reason": "within_radius" if verified else "outside_radius",
        "accuracyBucket": accuracy_bucket(accuracy_m),
    }
    if analytics_profile is not None:
        create_server_event(
            analytics_profile,
            Event.EventType.LOCATION_VERIFICATION_ATTEMPTED,
            event_data,
            course=activity.course,
        )
        if verified:
            create_server_event(
                analytics_profile,
                Event.EventType.START_VERIFIED if target == "start" else Event.EventType.FINISH_VERIFIED,
                {"courseId": activity.course_id, "target": target, "result": "success"},
                course=activity.course,
            )
    return activity, attempt, verified, False


@transaction.atomic
def verify_photo(profile: AnonymousProfile, activity_id, values: dict[str, Any]):
    activity = owned_activity(profile, activity_id, lock=True)
    if activity.status != Activity.Status.ACTIVE:
        raise APIError("ACTIVITY_NOT_ACTIVE", "진행 중인 활동만 인증할 수 있습니다.", 409)
    if not activity.start_verified_at:
        raise APIError("VERIFICATION_ORDER_INVALID", "출발 위치를 먼저 인증해 주세요.", 409)
    request_id = values.get("requestId") or f"verify_{uuid.uuid4()}"
    payload_hash = _verification_hash({
        "activityId": str(activity.id),
        "kind": VerificationAttempt.Kind.PHOTO,
        "fileType": values["fileType"],
        "fileSize": values["fileSize"],
    })
    previous = VerificationAttempt.objects.filter(request_id=request_id).first()
    if previous:
        if (
            previous.activity_id != activity.id
            or previous.kind != VerificationAttempt.Kind.PHOTO
            or not previous.payload_hash
            or not hmac.compare_digest(previous.payload_hash, payload_hash)
        ):
            raise APIError("REQUEST_ID_CONFLICT", "이미 다른 인증에 사용된 requestId입니다.", 409)
        return activity, previous, True
    attempt = VerificationAttempt.objects.create(
        activity=activity, request_id=request_id, payload_hash=payload_hash,
        kind=VerificationAttempt.Kind.PHOTO,
        result=VerificationAttempt.Result.SUCCESS,
        photo_content_type=values["fileType"], photo_size=values["fileSize"],
    )
    activity.photo_verified_at = activity.photo_verified_at or timezone.now()
    activity.photo_content_type = values["fileType"]
    activity.photo_size = values["fileSize"]
    activity.save(update_fields=("photo_verified_at", "photo_content_type", "photo_size", "updated_at"))
    create_server_event(
        profile, Event.EventType.PHOTO_VERIFIED,
        {"courseId": activity.course_id, "activityId": str(activity.id),
         "result": "success", "fileType": values["fileType"], "fileSize": values["fileSize"]},
        course=activity.course, activity_id=str(activity.id),
    )
    return activity, attempt, False


@transaction.atomic
def cancel_photo(profile: AnonymousProfile, activity_id) -> Activity:
    activity = owned_activity(profile, activity_id, lock=True)
    if activity.status != Activity.Status.ACTIVE:
        raise APIError("ACTIVITY_NOT_ACTIVE", "진행 중인 활동만 변경할 수 있습니다.", 409)
    activity.photo_verified_at = None
    activity.photo_content_type = ""
    activity.photo_size = None
    activity.finish_verified_at = None
    activity.save(update_fields=(
        "photo_verified_at", "photo_content_type", "photo_size", "finish_verified_at", "updated_at",
    ))
    VerificationAttempt.objects.create(
        activity=activity, request_id=f"verify_{uuid.uuid4()}",
        kind=VerificationAttempt.Kind.PHOTO, result=VerificationAttempt.Result.CANCELLED,
    )
    create_server_event(
        profile, Event.EventType.PHOTO_VERIFIED,
        {"courseId": activity.course_id, "activityId": str(activity.id), "result": "cancelled"},
        course=activity.course, activity_id=str(activity.id),
    )
    return activity


@transaction.atomic
def complete_activity(profile: AnonymousProfile, activity_id):
    activity = owned_activity(profile, activity_id, lock=True)
    existing = Completion.objects.select_related("course", "activity").filter(activity=activity).first()
    if existing:
        return existing, True
    if activity.status != Activity.Status.ACTIVE:
        raise APIError("ACTIVITY_NOT_ACTIVE", "진행 중인 활동만 완주할 수 있습니다.", 409)
    if not (activity.start_verified_at and activity.photo_verified_at and activity.finish_verified_at):
        raise APIError("VERIFICATION_INCOMPLETE", "출발, 사진, 도착 인증을 모두 완료해 주세요.", 409)
    now = timezone.now()
    duration_ms = max(1000, int((now - activity.started_at).total_seconds() * 1000))
    activity.status = Activity.Status.COMPLETED
    activity.completed_at = now
    activity.save(update_fields=("status", "completed_at", "updated_at"))
    completion = Completion.objects.create(
        activity=activity, profile=profile, course=activity.course,
        course_name=activity.course.name, distance=activity.course.distance,
        duration_ms=duration_ms, started_at=activity.started_at, completed_at=now,
    )
    create_server_event(
        profile, Event.EventType.COURSE_COMPLETED,
        {"courseId": activity.course_id, "activityId": str(activity.id),
         "result": "success", "distanceKm": activity.course.distance, "durationMs": duration_ms},
        course=activity.course, activity_id=str(activity.id),
    )
    return completion, False


def validate_event_data(value: Any, *, depth: int = 0, counter: list[int] | None = None) -> None:
    counter = counter if counter is not None else [0]
    counter[0] += 1
    if counter[0] > MAX_EVENT_ITEMS or depth > MAX_EVENT_DEPTH:
        raise APIError("EVENT_DATA_TOO_COMPLEX", "이벤트 상세 데이터가 너무 복잡합니다.", 400)
    if isinstance(value, dict):
        for key, item in value.items():
            normalized_key = re.sub(r"[^a-z0-9]", "", key.lower()) if isinstance(key, str) else ""
            if (
                not isinstance(key, str)
                or SENSITIVE_KEY_RE.search(key)
                or normalized_key in {"lat", "lng", "lon", "location"}
            ):
                raise APIError(
                    "SENSITIVE_DATA_REJECTED",
                    "민감 정보, 정밀 위치, 사진 원본은 전송할 수 없습니다.",
                    400,
                )
            validate_event_data(item, depth=depth + 1, counter=counter)
    elif isinstance(value, list):
        for item in value:
            validate_event_data(item, depth=depth + 1, counter=counter)
    elif value is not None and not isinstance(value, (str, int, float, bool)):
        raise APIError("INVALID_EVENT_DATA", "이벤트 상세 데이터는 JSON 값이어야 합니다.", 400)
    elif isinstance(value, float) and not math.isfinite(value):
        raise APIError("INVALID_EVENT_DATA", "유한한 숫자만 전송할 수 있습니다.", 400)


def _event_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@transaction.atomic
def ingest_event(profile: AnonymousProfile, values: dict[str, Any]):
    profile = AnonymousProfile.objects.select_for_update().get(pk=profile.pk)
    if not has_analytics_consent(profile):
        raise APIError("ANALYTICS_CONSENT_REQUIRED", "분석 데이터 수집 동의가 필요합니다.", 403)
    if values["consentEpoch"] != profile.analytics_consent_epoch:
        raise APIError(
            "CONSENT_EPOCH_EXPIRED",
            "분석 동의 세션이 변경되었습니다. 다시 연결해 주세요.",
            409,
        )
    data = values.get("data") or {}
    validate_event_data(data)
    raw_data = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    if len(raw_data.encode("utf-8")) > MAX_EVENT_DATA_BYTES:
        raise APIError("DATA_TOO_LARGE", "이벤트 상세 데이터가 너무 큽니다.", 413)
    event_type = values["eventType"]
    if event_type not in CLIENT_EVENT_TYPES:
        raise APIError("EVENT_TYPE_FORBIDDEN", "클라이언트가 기록할 수 없는 이벤트입니다.", 400)
    course = None
    restaurant = None
    course_id = str(data.get("courseId") or "").strip()
    if event_type in COURSE_REQUIRED_EVENTS and not course_id:
        raise APIError("COURSE_ID_REQUIRED", "코스 이벤트에는 courseId가 필요합니다.", 400)
    if course_id:
        course = Course.objects.filter(pk=course_id).first()
        if course is None:
            raise APIError("COURSE_NOT_FOUND", "코스를 찾을 수 없습니다.", 400)
    if event_type in RESTAURANT_REQUIRED_EVENTS:
        restaurant_id = str(data.get("restaurantId") or "").strip()
        if not restaurant_id:
            raise APIError("RESTAURANT_ID_REQUIRED", "맛집 이벤트에는 restaurantId가 필요합니다.", 400)
        restaurant = Restaurant.objects.filter(pk=restaurant_id).first()
        if restaurant is None:
            raise APIError("RESTAURANT_NOT_FOUND", "맛집을 찾을 수 없습니다.", 400)
        if course is not None and not restaurant.courses.filter(pk=course.pk).exists():
            raise APIError(
                "RESTAURANT_COURSE_MISMATCH",
                "맛집과 코스가 일치하지 않습니다.",
                400,
            )
    claimed_anonymous_id = values.get("anonymousId", "")
    if claimed_anonymous_id and claimed_anonymous_id != profile.anonymous_id:
        raise APIError("FORBIDDEN", "다른 사용자의 anonymousId는 사용할 수 없습니다.", 403)
    anonymous_id = profile.anonymous_id
    session_id = values.get("sessionId", "")
    journey_id = values.get("journeyId", "")
    activity_value = values.get("activityId")
    activity_id = str(activity_value) if activity_value else ""
    app_version = values.get("appVersion", "")
    if activity_id:
        linked_activity = Activity.objects.filter(pk=activity_id, profile=profile).first()
        if linked_activity is None:
            raise APIError("ACTIVITY_NOT_FOUND", "활동을 찾을 수 없습니다.", 400)
        if course is not None and linked_activity.course_id != course.pk:
            raise APIError("ACTIVITY_COURSE_MISMATCH", "활동과 코스가 일치하지 않습니다.", 400)
    hash_input = {
        "schemaVersion": values["schemaVersion"], "requestId": values["requestId"],
        "eventType": event_type, "profileId": str(profile.pk),
        "consentEpoch": str(values["consentEpoch"]),
        "sessionId": session_id, "journeyId": journey_id,
        "activityId": activity_id, "appVersion": app_version,
        "occurredAt": values["occurredAt"].isoformat(), "data": data,
    }
    payload_hash = _event_hash(hash_input)
    existing = Event.objects.filter(request_id=values["requestId"]).first()
    if existing:
        if existing.payload_hash == payload_hash:
            return existing, True
        raise APIError("REQUEST_ID_CONFLICT", "같은 requestId에 다른 이벤트 내용이 전송되었습니다.", 409)
    try:
        with transaction.atomic():
            event = Event.objects.create(
                request_id=values["requestId"], payload_hash=payload_hash,
                schema_version=values["schemaVersion"], event_type=event_type,
                profile=profile, anonymous_id=anonymous_id, nickname="",
                session_id=session_id, journey_id=journey_id,
                activity_id=activity_id, app_version=app_version,
                occurred_at=values["occurredAt"], data=data, course=course,
                restaurant=restaurant, source=Event.Source.CLIENT,
            )
    except IntegrityError:
        existing = Event.objects.get(request_id=values["requestId"])
        if existing.payload_hash == payload_hash:
            return existing, True
        raise APIError("REQUEST_ID_CONFLICT", "같은 requestId에 다른 이벤트 내용이 전송되었습니다.", 409)
    return event, False


def purge_expired_analytics(*, now=None) -> int:
    """Delete analytics older than the configured retention window.

    Deployments can call this helper from their scheduler without granting the
    public API any deletion capability.
    """

    retention_days = int(getattr(settings, "ANALYTICS_RETENTION_DAYS", 395))
    if not 1 <= retention_days <= 3650:
        raise ValueError("ANALYTICS_RETENTION_DAYS must be between 1 and 3650")
    cutoff = (now or timezone.now()) - timedelta(days=retention_days)
    event_deleted, _details = Event.objects.filter(received_at__lt=cutoff).delete()
    attempt_deleted, _details = VerificationAttempt.objects.filter(created_at__lt=cutoff).delete()
    return event_deleted + attempt_deleted


def maybe_purge_expired_analytics() -> int:
    """Run retention at most once per day per configured cache backend."""

    day = timezone.localdate().isoformat()
    cache_key = f"hondigil:analytics-retention:{day}"
    if not cache.add(cache_key, "running", timeout=60 * 60 * 48):
        return 0
    try:
        deleted = purge_expired_analytics()
    except Exception:  # Keep ingestion available; clear the key so a later request retries.
        cache.delete(cache_key)
        logger.exception("Automatic analytics retention failed")
        return 0
    cache.set(cache_key, "complete", timeout=60 * 60 * 48)
    return deleted


@transaction.atomic
def erase_profile_analytics(
    profile: AnonymousProfile, *, withdraw: bool = False
) -> tuple[int, uuid.UUID | None]:
    """Delete analytics without deleting product/activity records.

    Keeping consent after a delete starts a new consent epoch.  Dashboard
    queries use that timestamp as their lower bound, so older Activity and
    VerificationAttempt rows cannot silently reappear in aggregate KPIs.
    """

    profile = AnonymousProfile.objects.select_for_update().get(pk=profile.pk)
    deleted, _details = Event.objects.filter(
        Q(profile=profile) | Q(anonymous_id=profile.anonymous_id)
    ).delete()
    if withdraw:
        profile.analytics_consent_version = 0
        profile.analytics_consent_granted_at = None
        profile.analytics_consent_epoch = None
        profile.save(update_fields=(
            "analytics_consent_version", "analytics_consent_granted_at",
            "analytics_consent_epoch", "updated_at",
        ))
    elif has_analytics_consent(profile):
        profile.analytics_consent_granted_at = timezone.now()
        profile.analytics_consent_epoch = uuid.uuid4()
        profile.save(update_fields=(
            "analytics_consent_granted_at", "analytics_consent_epoch", "updated_at",
        ))
        create_server_event(
            profile,
            Event.EventType.USER_VISITED,
            {"result": "success"},
        )
    return deleted, profile.analytics_consent_epoch


@transaction.atomic
def erase_profile_data(profile: AnonymousProfile) -> None:
    """Erase a profile's activity and analytics history without deleting its identity."""

    Event.objects.filter(Q(profile=profile) | Q(anonymous_id=profile.anonymous_id)).delete()
    Activity.objects.filter(profile=profile).delete()


@transaction.atomic
def erase_profile(profile: AnonymousProfile, request) -> None:
    analytics_profile_id = request.session.get("analytics_profile_id")
    profile_ids = {profile.pk}
    if analytics_profile_id and str(analytics_profile_id) != str(profile.pk):
        profile_ids.add(analytics_profile_id)
    locked_profiles = {
        str(item.pk): item
        for item in AnonymousProfile.objects.select_for_update()
        .filter(pk__in=profile_ids)
        .order_by("pk")
    }
    product_profile = locked_profiles.get(str(profile.pk))
    analytics_profile = locked_profiles.get(str(analytics_profile_id))
    if analytics_profile is not None and analytics_profile.nickname == "":
        Event.objects.filter(
            Q(profile=analytics_profile)
            | Q(anonymous_id=analytics_profile.anonymous_id)
        ).delete()
        analytics_profile.delete()
    if product_profile is not None:
        Event.objects.filter(
            Q(profile=product_profile)
            | Q(anonymous_id=product_profile.anonymous_id)
        ).delete()
        product_profile.delete()
    request.session.flush()
