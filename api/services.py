"""Transactional domain services for the Hondigil API."""

from __future__ import annotations

import hashlib
import json
import math
import re
import uuid
from typing import Any

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import APIException

from .models import (
    Activity, AnonymousProfile, Completion, Course, Event, Restaurant,
    VerificationAttempt,
)


GPS_RADIUS_METERS = 300.0
MAX_EVENT_BYTES = 64 * 1024
MAX_EVENT_DATA_BYTES = 12 * 1024
MAX_EVENT_DEPTH = 6
MAX_EVENT_ITEMS = 300
SENSITIVE_KEY_RE = re.compile(
    r"(?:password|passwd|secret|token|authorization|cookie|photo.?base64|image.?base64|data.?url|file.?data)",
    re.IGNORECASE,
)
COURSE_EVENTS = {
    Event.EventType.COURSE_VIEWED, Event.EventType.COURSE_STARTED,
    Event.EventType.START_VERIFIED, Event.EventType.FINISH_VERIFIED,
    Event.EventType.PHOTO_VERIFIED, Event.EventType.COURSE_COMPLETED,
}
RESTAURANT_EVENTS = {Event.EventType.RESTAURANT_CLICKED, Event.EventType.DIRECTIONS_CLICKED}


class APIError(APIException):
    def __init__(self, code: str, message: str, status_code: int = 400):
        self.status_code = status_code
        self.detail = {"ok": False, "code": code, "message": message}


def profile_for_request(request, *, required: bool = True) -> AnonymousProfile | None:
    profile_id = request.session.get("anonymous_profile_id")
    profile = AnonymousProfile.objects.filter(pk=profile_id).first() if profile_id else None
    if required and profile is None:
        raise APIError("PROFILE_REQUIRED", "먼저 닉네임을 등록해 주세요.", 401)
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
) -> Event:
    now = timezone.now()
    return Event.objects.create(
        request_id=f"srv_{uuid.uuid4()}", schema_version=1, event_type=event_type,
        profile=profile, anonymous_id=profile.anonymous_id, nickname=profile.nickname,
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
        {"courseId": course.id, "courseName": course.name, "result": "success"},
        course=course,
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
    return radius * 2 * math.atan2(math.sqrt(value), math.sqrt(1 - value))


@transaction.atomic
def verify_location(profile: AnonymousProfile, activity_id, values: dict[str, Any]):
    activity = owned_activity(profile, activity_id, lock=True)
    if activity.status != Activity.Status.ACTIVE:
        raise APIError("ACTIVITY_NOT_ACTIVE", "진행 중인 활동만 인증할 수 있습니다.", 409)
    target = values["target"]
    if target == "finish" and not (activity.start_verified_at and activity.photo_verified_at):
        raise APIError("VERIFICATION_ORDER_INVALID", "출발과 사진 인증을 먼저 완료해 주세요.", 409)
    kind = VerificationAttempt.Kind.START_LOCATION if target == "start" else VerificationAttempt.Kind.FINISH_LOCATION
    request_id = values.get("requestId") or f"verify_{uuid.uuid4()}"
    previous = VerificationAttempt.objects.filter(request_id=request_id).first()
    if previous:
        if previous.activity_id != activity.id or previous.kind != kind:
            raise APIError("REQUEST_ID_CONFLICT", "이미 다른 인증에 사용된 requestId입니다.", 409)
        return activity, previous, previous.result == VerificationAttempt.Result.SUCCESS, True

    target_lat = activity.course.start_lat if target == "start" else activity.course.end_lat
    target_lng = activity.course.start_lng if target == "start" else activity.course.end_lng
    distance = haversine_meters(values["latitude"], values["longitude"], target_lat, target_lng)
    base_radius = float(getattr(settings, "GPS_RADIUS_METERS", GPS_RADIUS_METERS))
    effective_radius = base_radius + min(values["accuracyM"], 100.0)
    verified = distance <= effective_radius
    attempt = VerificationAttempt.objects.create(
        activity=activity, request_id=request_id, kind=kind,
        result=VerificationAttempt.Result.SUCCESS if verified else VerificationAttempt.Result.FAILURE,
        lat=values["latitude"], lng=values["longitude"], accuracy_m=values["accuracyM"],
        distance_m=distance, effective_radius_m=effective_radius,
        target_lat=target_lat, target_lng=target_lng,
    )
    if verified:
        field = "start_verified_at" if target == "start" else "finish_verified_at"
        if getattr(activity, field) is None:
            setattr(activity, field, timezone.now())
            activity.save(update_fields=(field, "updated_at"))
    create_server_event(
        profile,
        Event.EventType.START_VERIFIED if target == "start" else Event.EventType.FINISH_VERIFIED,
        {
            "courseId": activity.course_id, "courseName": activity.course.name,
            "target": target, "result": "success" if verified else "failure",
            "latitude": values["latitude"], "longitude": values["longitude"],
            "accuracyM": round(values["accuracyM"]), "distanceM": round(distance),
        },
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
    previous = VerificationAttempt.objects.filter(request_id=request_id).first()
    if previous:
        if previous.activity_id != activity.id or previous.kind != VerificationAttempt.Kind.PHOTO:
            raise APIError("REQUEST_ID_CONFLICT", "이미 다른 인증에 사용된 requestId입니다.", 409)
        return activity, previous, True
    attempt = VerificationAttempt.objects.create(
        activity=activity, request_id=request_id, kind=VerificationAttempt.Kind.PHOTO,
        result=VerificationAttempt.Result.SUCCESS,
        photo_content_type=values["fileType"], photo_size=values["fileSize"],
    )
    activity.photo_verified_at = activity.photo_verified_at or timezone.now()
    activity.photo_content_type = values["fileType"]
    activity.photo_size = values["fileSize"]
    activity.save(update_fields=("photo_verified_at", "photo_content_type", "photo_size", "updated_at"))
    create_server_event(
        profile, Event.EventType.PHOTO_VERIFIED,
        {"courseId": activity.course_id, "courseName": activity.course.name,
         "result": "success", "fileType": values["fileType"], "fileSize": values["fileSize"]},
        course=activity.course,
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
        {"courseId": activity.course_id, "courseName": activity.course.name, "result": "cancelled"},
        course=activity.course,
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
        {"courseId": activity.course_id, "courseName": activity.course.name,
         "result": "success", "distanceKm": activity.course.distance, "durationMs": duration_ms},
        course=activity.course,
    )
    return completion, False


def validate_event_data(value: Any, *, depth: int = 0, counter: list[int] | None = None) -> None:
    counter = counter if counter is not None else [0]
    counter[0] += 1
    if counter[0] > MAX_EVENT_ITEMS or depth > MAX_EVENT_DEPTH:
        raise APIError("EVENT_DATA_TOO_COMPLEX", "이벤트 상세 데이터가 너무 복잡합니다.", 400)
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str) or SENSITIVE_KEY_RE.search(key):
                raise APIError("SENSITIVE_DATA_REJECTED", "비밀번호, 토큰, 사진 원본은 전송할 수 없습니다.", 400)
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


def ingest_event(profile: AnonymousProfile | None, values: dict[str, Any]):
    data = values.get("data") or {}
    validate_event_data(data)
    raw_data = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    if len(raw_data.encode("utf-8")) > MAX_EVENT_DATA_BYTES:
        raise APIError("DATA_TOO_LARGE", "이벤트 상세 데이터가 너무 큽니다.", 413)
    event_type = values["eventType"]
    course = None
    restaurant = None
    if event_type in COURSE_EVENTS:
        course_id = str(data.get("courseId") or "").strip()
        if not course_id:
            raise APIError("COURSE_ID_REQUIRED", "코스 이벤트에는 courseId가 필요합니다.", 400)
        course = Course.objects.filter(pk=course_id).first()
        if course is None:
            raise APIError("COURSE_NOT_FOUND", "코스를 찾을 수 없습니다.", 400)
    if event_type in RESTAURANT_EVENTS:
        restaurant_id = str(data.get("restaurantId") or "").strip()
        if not restaurant_id:
            raise APIError("RESTAURANT_ID_REQUIRED", "맛집 이벤트에는 restaurantId가 필요합니다.", 400)
        restaurant = Restaurant.objects.filter(pk=restaurant_id).first()
        if restaurant is None:
            raise APIError("RESTAURANT_NOT_FOUND", "맛집을 찾을 수 없습니다.", 400)
    anonymous_id = profile.anonymous_id if profile else values.get("anonymousId", "")
    nickname = profile.nickname if profile else values.get("nickname", "")
    hash_input = {
        "schemaVersion": values["schemaVersion"], "requestId": values["requestId"],
        "eventType": event_type, "anonymousId": anonymous_id, "nickname": nickname,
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
                profile=profile, anonymous_id=anonymous_id, nickname=nickname,
                occurred_at=values["occurredAt"], data=data, course=course,
                restaurant=restaurant, source=Event.Source.CLIENT,
            )
    except IntegrityError:
        existing = Event.objects.get(request_id=values["requestId"])
        if existing.payload_hash == payload_hash:
            return existing, True
        raise APIError("REQUEST_ID_CONFLICT", "같은 requestId에 다른 이벤트 내용이 전송되었습니다.", 409)
    return event, False


@transaction.atomic
def erase_profile_data(profile: AnonymousProfile) -> None:
    """Erase a profile's activity and analytics history without deleting its identity."""

    Event.objects.filter(Q(profile=profile) | Q(anonymous_id=profile.anonymous_id)).delete()
    Activity.objects.filter(profile=profile).delete()


@transaction.atomic
def erase_profile(profile: AnonymousProfile, request) -> None:
    Event.objects.filter(Q(profile=profile) | Q(anonymous_id=profile.anonymous_id)).delete()
    profile.delete()
    request.session.flush()
