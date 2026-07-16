"""DRF serializers for the public Hondigil API.

The browser application uses camelCase keys, so these serializers deliberately
keep that wire format while the models retain idiomatic snake_case names.
"""

from __future__ import annotations

import re
import unicodedata

from rest_framework import serializers

from .models import Activity, AnonymousProfile, Completion, Course, Event, Restaurant


REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{8,100}$")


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
    eventType = serializers.ChoiceField(choices=Event.EventType.values)
    anonymousId = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    nickname = serializers.CharField(max_length=30, required=False, allow_blank=True, default="")
    occurredAt = serializers.DateTimeField()
    data = serializers.DictField(required=False, default=dict)

    def validate_schemaVersion(self, value: int) -> int:
        if value != 1:
            raise serializers.ValidationError("지원하지 않는 이벤트 스키마 버전입니다.")
        return value


class EventSerializer(serializers.ModelSerializer):
    schemaVersion = serializers.IntegerField(source="schema_version", read_only=True)
    requestId = serializers.CharField(source="request_id", read_only=True)
    eventType = serializers.CharField(source="event_type", read_only=True)
    anonymousId = serializers.CharField(source="anonymous_id", read_only=True)
    occurredAt = serializers.DateTimeField(source="occurred_at", read_only=True)
    receivedAt = serializers.DateTimeField(source="received_at", read_only=True)

    class Meta:
        model = Event
        fields = (
            "schemaVersion", "requestId", "eventType", "anonymousId", "nickname",
            "occurredAt", "receivedAt", "data", "source",
        )
