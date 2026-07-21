"""DRF serializers for the public Hondigil API.

The browser application uses camelCase keys, so these serializers deliberately
keep that wire format while the models retain idiomatic snake_case names.
"""

from __future__ import annotations

import math
import re
import unicodedata
from datetime import timedelta

from django.utils import timezone
from rest_framework import serializers

from .models import Activity, AnonymousProfile, Completion, Course, Event, Restaurant


REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{8,100}$")
APP_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,39}$")
SLUG_VALUE_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
MAX_EVENT_AGE = timedelta(days=30)
MAX_EVENT_FUTURE_SKEW = timedelta(minutes=10)

CLIENT_EVENT_TYPES = (
    Event.EventType.PAGE_VIEWED,
    Event.EventType.COURSE_VIEWED,
    Event.EventType.COURSE_FLOW_STARTED,
    Event.EventType.COURSE_FLOW_COMPLETED,
    Event.EventType.RESTAURANT_IMPRESSION,
    Event.EventType.RESTAURANT_CLICKED,
    Event.EventType.DIRECTIONS_CLICKED,
    Event.EventType.GEOLOCATION_RESULT,
    Event.EventType.ANALYTICS_DELIVERY_REPORT,
)

PAGE_NAMES = {
    "home", "courses", "course_detail", "activity", "completion",
    "room", "history", "settings", "restaurants",
}
ACTIVITY_MODES = {"demo", "gps"}
COURSE_FLOW_EVENTS = {
    Event.EventType.COURSE_FLOW_STARTED,
    Event.EventType.COURSE_FLOW_COMPLETED,
}
DELIVERY_REPORT_FIELDS = {
    "generatedCount", "acknowledgedCount", "rejectedCount",
    "droppedCount", "queueDepth",
}
GEOLOCATION_RESULTS = {
    "success", "permission_denied", "unavailable", "timeout", "error",
}
ACCURACY_BUCKETS = {"under_25m", "25_to_50m", "50_to_100m", "over_100m"}


def _event_string(
    data: dict,
    name: str,
    *,
    required: bool = True,
    max_length: int = 80,
    choices: set[str] | None = None,
) -> str:
    value = data.get(name)
    if value in (None, "") and not required:
        return ""
    if not isinstance(value, str) or not value or len(value) > max_length:
        raise serializers.ValidationError({"data": {name: "올바른 문자열 값을 보내 주세요."}})
    if choices is not None and value not in choices:
        raise serializers.ValidationError({"data": {name: "허용되지 않은 값입니다."}})
    return value


def _event_slug(data: dict, name: str, *, required: bool = True) -> str:
    value = _event_string(data, name, required=required)
    if value and not SLUG_VALUE_RE.fullmatch(value):
        raise serializers.ValidationError({"data": {name: "올바른 식별자를 보내 주세요."}})
    return value


def _validate_client_event_data(event_type: str, data: dict) -> None:
    if event_type == Event.EventType.PAGE_VIEWED:
        allowed = {"page", "courseId"}
        _event_string(data, "page", max_length=40, choices=PAGE_NAMES)
        _event_slug(data, "courseId", required=False)
    elif event_type == Event.EventType.COURSE_VIEWED:
        allowed = {"courseId", "mode"}
        _event_slug(data, "courseId")
        _event_string(data, "mode", required=False, max_length=10, choices=ACTIVITY_MODES)
    elif event_type in COURSE_FLOW_EVENTS:
        allowed = {"courseId", "mode"}
        _event_slug(data, "courseId")
        _event_string(data, "mode", max_length=10, choices=ACTIVITY_MODES)
    elif event_type in {
        Event.EventType.RESTAURANT_IMPRESSION,
        Event.EventType.RESTAURANT_CLICKED,
        Event.EventType.DIRECTIONS_CLICKED,
    }:
        allowed = {"restaurantId", "courseId"}
        _event_slug(data, "restaurantId")
        _event_slug(data, "courseId", required=False)
    elif event_type == Event.EventType.GEOLOCATION_RESULT:
        allowed = {"courseId", "result"}
        _event_slug(data, "courseId")
        result = _event_string(
            data, "result", max_length=24, choices=GEOLOCATION_RESULTS
        )
        if result == "success":
            allowed.add("accuracyBucket")
            _event_string(
                data,
                "accuracyBucket",
                max_length=20,
                choices=ACCURACY_BUCKETS,
            )
    elif event_type == Event.EventType.ANALYTICS_DELIVERY_REPORT:
        allowed = DELIVERY_REPORT_FIELDS
        for name in DELIVERY_REPORT_FIELDS:
            value = data.get(name)
            if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 10_000:
                raise serializers.ValidationError({
                    "data": {name: "0 이상 10,000 이하의 정수를 보내 주세요."},
                })
        accounted = (
            data["acknowledgedCount"]
            + data["rejectedCount"]
            + data["droppedCount"]
            + data["queueDepth"]
        )
        if data["generatedCount"] != accounted:
            raise serializers.ValidationError({
                "data": "generatedCount는 처리·거부·폐기·대기 이벤트 수의 합이어야 합니다.",
            })
    else:  # Defensive: ChoiceField should reject this before object validation.
        raise serializers.ValidationError({"eventType": "클라이언트가 기록할 수 없는 이벤트입니다."})

    unexpected = sorted(set(data) - allowed)
    if unexpected:
        raise serializers.ValidationError({
            "data": {"unexpectedFields": unexpected},
        })


class ProfileSerializer(serializers.ModelSerializer):
    id = serializers.CharField(source="anonymous_id", read_only=True)
    anonymousId = serializers.CharField(source="anonymous_id", read_only=True)
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)
    lastVisitedAt = serializers.DateTimeField(source="last_seen_at", read_only=True)

    class Meta:
        model = AnonymousProfile
        fields = ("id", "anonymousId", "nickname", "createdAt", "lastVisitedAt")


class NicknameSerializer(serializers.Serializer):
    nickname = serializers.CharField(min_length=2, max_length=12, trim_whitespace=True)

    def validate_nickname(self, value: str) -> str:
        value = unicodedata.normalize("NFKC", value)
        value = re.sub(r"[\x00-\x1f\x7f]", "", value)
        value = re.sub(r"\s+", " ", value).strip()
        if not 2 <= len(value) <= 12:
            raise serializers.ValidationError("닉네임은 2자 이상 12자 이하로 입력해 주세요.")
        return value


class CourseSerializer(serializers.ModelSerializer):
    typeLabel = serializers.CharField(source="type_label", read_only=True)
    durationMin = serializers.IntegerField(source="duration_min", read_only=True)
    imageAlt = serializers.CharField(source="image_alt", read_only=True)
    startName = serializers.CharField(source="start_name", read_only=True)
    endName = serializers.CharField(source="end_name", read_only=True)
    start = serializers.SerializerMethodField()
    end = serializers.SerializerMethodField()

    class Meta:
        model = Course
        fields = (
            "id", "name", "type", "typeLabel", "distance", "durationMin",
            "difficulty", "region", "description", "image", "imageAlt",
            "startName", "endName", "start", "end", "route", "caution", "supplies",
        )

    def get_start(self, obj: Course) -> list[float]:
        return [obj.start_lat, obj.start_lng]

    def get_end(self, obj: Course) -> list[float]:
        return [obj.end_lat, obj.end_lng]


class RestaurantSerializer(serializers.ModelSerializer):
    courseIds = serializers.SerializerMethodField()

    class Meta:
        model = Restaurant
        fields = (
            "id", "courseIds", "name", "category", "distance", "hours",
            "description", "menu", "query", "lat", "lng",
        )

    def get_courseIds(self, obj: Restaurant) -> list[str]:
        return [str(value) for value in obj.courses.values_list("id", flat=True)]


class ActivitySerializer(serializers.ModelSerializer):
    courseId = serializers.CharField(source="course_id", read_only=True)
    startedAt = serializers.DateTimeField(source="started_at", read_only=True)
    startVerified = serializers.SerializerMethodField()
    photoVerified = serializers.SerializerMethodField()
    finishVerified = serializers.SerializerMethodField()
    currentStep = serializers.SerializerMethodField()
    photoName = serializers.SerializerMethodField()

    class Meta:
        model = Activity
        fields = (
            "id", "courseId", "status", "startedAt", "startVerified",
            "photoVerified", "finishVerified", "photoName", "currentStep",
        )

    def get_startVerified(self, obj: Activity) -> bool:
        return obj.start_verified_at is not None

    def get_photoVerified(self, obj: Activity) -> bool:
        return obj.photo_verified_at is not None

    def get_finishVerified(self, obj: Activity) -> bool:
        return obj.finish_verified_at is not None

    def get_photoName(self, obj: Activity) -> str:
        return ""

    def get_currentStep(self, obj: Activity) -> str:
        if obj.start_verified_at and obj.photo_verified_at and obj.finish_verified_at:
            return "complete"
        if obj.start_verified_at and obj.photo_verified_at:
            return "finish"
        if obj.start_verified_at:
            return "photo"
        return "start"


class StartActivitySerializer(serializers.Serializer):
    courseId = serializers.SlugField(max_length=80)


class LocationVerificationSerializer(serializers.Serializer):
    requestId = serializers.RegexField(REQUEST_ID_RE, required=False)
    target = serializers.ChoiceField(choices=("start", "finish"))
    latitude = serializers.FloatField(min_value=-90, max_value=90)
    longitude = serializers.FloatField(min_value=-180, max_value=180)
    accuracyM = serializers.FloatField(min_value=0, max_value=100_000)

    def _finite(self, value: float) -> float:
        if not math.isfinite(value):
            raise serializers.ValidationError("유한한 숫자만 보낼 수 있습니다.")
        return value

    def validate_latitude(self, value: float) -> float:
        return self._finite(value)

    def validate_longitude(self, value: float) -> float:
        return self._finite(value)

    def validate_accuracyM(self, value: float) -> float:
        return self._finite(value)


class PhotoVerificationSerializer(serializers.Serializer):
    requestId = serializers.RegexField(REQUEST_ID_RE, required=False)
    fileType = serializers.CharField(max_length=100)
    fileSize = serializers.IntegerField(min_value=1, max_value=10 * 1024 * 1024)
    fileName = serializers.CharField(max_length=255, required=False, allow_blank=True, write_only=True)

    def validate_fileType(self, value: str) -> str:
        value = value.strip().lower()
        if not value.startswith("image/"):
            raise serializers.ValidationError("이미지 MIME 형식만 사용할 수 있습니다.")
        return value


class CompletionSerializer(serializers.ModelSerializer):
    activityId = serializers.UUIDField(source="activity_id", read_only=True)
    courseId = serializers.CharField(source="course_id", read_only=True)
    courseName = serializers.CharField(source="course_name", read_only=True)
    durationMs = serializers.IntegerField(source="duration_ms", read_only=True)
    startedAt = serializers.DateTimeField(source="started_at", read_only=True)
    completedAt = serializers.DateTimeField(source="completed_at", read_only=True)
    startVerified = serializers.SerializerMethodField()
    photoVerified = serializers.SerializerMethodField()
    finishVerified = serializers.SerializerMethodField()

    class Meta:
        model = Completion
        fields = (
            "id", "activityId", "courseId", "courseName", "distance", "durationMs",
            "startedAt", "completedAt", "startVerified", "photoVerified", "finishVerified",
        )

    def get_startVerified(self, obj: Completion) -> bool:
        return True

    def get_photoVerified(self, obj: Completion) -> bool:
        return True

    def get_finishVerified(self, obj: Completion) -> bool:
        return True


class EventInputSerializer(serializers.Serializer):
    schemaVersion = serializers.IntegerField(default=1)
    requestId = serializers.RegexField(REQUEST_ID_RE)
    eventType = serializers.ChoiceField(choices=CLIENT_EVENT_TYPES)
    consentEpoch = serializers.UUIDField()
    anonymousId = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    nickname = serializers.CharField(max_length=30, required=False, allow_blank=True, default="")
    sessionId = serializers.RegexField(REQUEST_ID_RE, required=False, allow_blank=True, default="")
    journeyId = serializers.RegexField(REQUEST_ID_RE, required=False, allow_blank=True, default="")
    activityId = serializers.UUIDField(required=False, allow_null=True, default=None)
    appVersion = serializers.RegexField(APP_VERSION_RE, required=False, allow_blank=True, default="")
    occurredAt = serializers.DateTimeField()
    data = serializers.DictField(required=False, default=dict)

    def validate_schemaVersion(self, value: int) -> int:
        if value != 1:
            raise serializers.ValidationError("지원하지 않는 이벤트 스키마 버전입니다.")
        return value

    def validate(self, attrs):
        unexpected = sorted(set(self.initial_data) - set(self.fields))
        if unexpected:
            raise serializers.ValidationError({"unexpectedFields": unexpected})

        occurred_at = attrs["occurredAt"]
        now = timezone.now()
        if occurred_at < now - MAX_EVENT_AGE:
            raise serializers.ValidationError({"occurredAt": "30일보다 오래된 이벤트는 보낼 수 없습니다."})
        if occurred_at > now + MAX_EVENT_FUTURE_SKEW:
            raise serializers.ValidationError({"occurredAt": "서버 시간보다 10분 이상 미래일 수 없습니다."})

        _validate_client_event_data(attrs["eventType"], attrs["data"])
        if attrs["eventType"] in COURSE_FLOW_EVENTS and not attrs["journeyId"]:
            raise serializers.ValidationError({"journeyId": "코스 이용 이벤트에는 journeyId가 필요합니다."})
        if attrs["eventType"] not in COURSE_FLOW_EVENTS and attrs["journeyId"]:
            raise serializers.ValidationError({"journeyId": "이 이벤트에는 journeyId를 보낼 수 없습니다."})
        return attrs


class EventSerializer(serializers.ModelSerializer):
    schemaVersion = serializers.IntegerField(source="schema_version", read_only=True)
    requestId = serializers.CharField(source="request_id", read_only=True)
    eventType = serializers.CharField(source="event_type", read_only=True)
    anonymousId = serializers.CharField(source="anonymous_id", read_only=True)
    sessionId = serializers.CharField(source="session_id", read_only=True)
    journeyId = serializers.CharField(source="journey_id", read_only=True)
    activityId = serializers.CharField(source="activity_id", read_only=True)
    appVersion = serializers.CharField(source="app_version", read_only=True)
    occurredAt = serializers.DateTimeField(source="occurred_at", read_only=True)
    receivedAt = serializers.DateTimeField(source="received_at", read_only=True)

    class Meta:
        model = Event
        fields = (
            "schemaVersion", "requestId", "eventType", "anonymousId", "nickname",
            "sessionId", "journeyId", "activityId", "appVersion", "occurredAt", "receivedAt",
            "data", "source",
        )
