"""Database models for the Hondigil service."""

from __future__ import annotations

import json
import math
import re
import uuid

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone


def _number(value, label: str) -> float:
    """Return a finite number while rejecting booleans and JSON oddities."""

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(f"{label}은(는) 숫자여야 합니다.")
    number = float(value)
    if not math.isfinite(number):
        raise ValidationError(f"{label}은(는) 유한한 숫자여야 합니다.")
    return number


def validate_latitude(value: float) -> None:
    latitude = _number(value, "위도")
    if not -90 <= latitude <= 90:
        raise ValidationError("위도는 -90 이상 90 이하여야 합니다.")


def validate_longitude(value: float) -> None:
    longitude = _number(value, "경도")
    if not -180 <= longitude <= 180:
        raise ValidationError("경도는 -180 이상 180 이하여야 합니다.")


def validate_route(value: object) -> None:
    """Validate a GeoJSON-like list of ``[latitude, longitude]`` pairs."""

    if not isinstance(value, list) or len(value) < 2:
        raise ValidationError("경로는 두 개 이상의 좌표를 가진 배열이어야 합니다.")
    if len(value) > 10_000:
        raise ValidationError("경로 좌표는 10,000개를 넘을 수 없습니다.")

    for index, point in enumerate(value):
        if not isinstance(point, (list, tuple)) or len(point) != 2:
            raise ValidationError(f"경로의 {index + 1}번째 값은 [위도, 경도] 형식이어야 합니다.")
        try:
            validate_latitude(point[0])
            validate_longitude(point[1])
        except ValidationError as error:
            raise ValidationError(f"경로의 {index + 1}번째 좌표가 올바르지 않습니다: {error.message}") from error


def validate_supplies(value: object) -> None:
    if not isinstance(value, list):
        raise ValidationError("준비물은 문자열 배열이어야 합니다.")
    if len(value) > 50:
        raise ValidationError("준비물은 50개를 넘을 수 없습니다.")
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise ValidationError("준비물은 비어 있지 않은 문자열이어야 합니다.")
        if len(item) > 100:
            raise ValidationError("준비물 한 항목은 100자를 넘을 수 없습니다.")


_FORBIDDEN_EVENT_KEY_PARTS = (
    "password",
    "passwd",
    "token",
    "cookie",
    "authorization",
    "secret",
    "base64",
    "photodata",
    "imagedata",
    "latitude",
    "longitude",
    "coordinates",
    "geolocation",
    "targetlat",
    "targetlng",
)


def validate_event_data(value: object) -> None:
    """Bound event JSON and keep credentials/photo bodies out of analytics."""

    if not isinstance(value, dict):
        raise ValidationError("이벤트 data는 JSON 객체여야 합니다.")

    try:
        encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    except (TypeError, ValueError) as error:
        raise ValidationError("이벤트 data는 JSON으로 직렬화할 수 있어야 합니다.") from error
    if len(encoded.encode("utf-8")) > 16 * 1024:
        raise ValidationError("이벤트 data는 16KB를 넘을 수 없습니다.")

    def inspect(item: object, depth: int) -> None:
        if depth > 5:
            raise ValidationError("이벤트 data의 중첩 깊이는 5단계를 넘을 수 없습니다.")
        if isinstance(item, dict):
            if len(item) > 100:
                raise ValidationError("이벤트 data 객체의 항목은 100개를 넘을 수 없습니다.")
            for key, nested in item.items():
                normalized = re.sub(r"[^a-z0-9]", "", str(key).lower())
                if (
                    normalized in {"lat", "lng", "lon", "location"}
                    or any(part in normalized for part in _FORBIDDEN_EVENT_KEY_PARTS)
                ):
                    raise ValidationError(f"이벤트 data에 민감한 필드 '{key}'을(를) 포함할 수 없습니다.")
                inspect(nested, depth + 1)
        elif isinstance(item, list):
            if len(item) > 100:
                raise ValidationError("이벤트 data 배열의 항목은 100개를 넘을 수 없습니다.")
            for nested in item:
                inspect(nested, depth + 1)
        elif isinstance(item, str) and len(item) > 4_000:
            raise ValidationError("이벤트 data 문자열 한 항목은 4,000자를 넘을 수 없습니다.")

    inspect(value, 0)


class AnonymousProfile(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    nickname = models.CharField(max_length=12, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    last_seen_at = models.DateTimeField(default=timezone.now, db_index=True)
    analytics_consent_version = models.PositiveSmallIntegerField(default=0)
    analytics_consent_granted_at = models.DateTimeField(null=True, blank=True)
    analytics_consent_epoch = models.UUIDField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ("-last_seen_at",)
        verbose_name = "익명 사용자"
        verbose_name_plural = "익명 사용자"

    @property
    def anonymous_id(self) -> str:
        return f"anon_{self.id}"

    def __str__(self) -> str:
        return self.nickname or self.anonymous_id


class Course(models.Model):
    class Type(models.TextChoices):
        WALK = "walk", "걷기"
        RUN = "run", "러닝"

    id = models.SlugField(primary_key=True, max_length=80)
    name = models.CharField(max_length=120)
    type = models.CharField(max_length=10, choices=Type.choices, db_index=True)
    type_label = models.CharField(max_length=20)
    distance = models.FloatField(validators=[MinValueValidator(0.1)])
    duration_min = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    difficulty = models.CharField(max_length=20, db_index=True)
    region = models.CharField(max_length=80)
    description = models.TextField()
    image = models.URLField(max_length=500)
    image_alt = models.CharField(max_length=200)
    start_name = models.CharField(max_length=120)
    end_name = models.CharField(max_length=120)
    start_lat = models.FloatField(validators=[validate_latitude])
    start_lng = models.FloatField(validators=[validate_longitude])
    end_lat = models.FloatField(validators=[validate_latitude])
    end_lng = models.FloatField(validators=[validate_longitude])
    route = models.JSONField(default=list, validators=[validate_route])
    caution = models.TextField()
    supplies = models.JSONField(default=list, validators=[validate_supplies])
    sort_order = models.PositiveIntegerField(default=0, db_index=True)
    active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ("sort_order", "name")
        verbose_name = "코스"
        verbose_name_plural = "코스"

    def __str__(self) -> str:
        return self.name


class Restaurant(models.Model):
    id = models.SlugField(primary_key=True, max_length=80)
    courses = models.ManyToManyField(Course, related_name="restaurants")
    name = models.CharField(max_length=120)
    category = models.CharField(max_length=80)
    distance = models.CharField(max_length=30)
    hours = models.CharField(max_length=80)
    description = models.TextField()
    menu = models.CharField(max_length=120)
    query = models.CharField(max_length=200)
    lat = models.FloatField(validators=[validate_latitude])
    lng = models.FloatField(validators=[validate_longitude])
    sort_order = models.PositiveIntegerField(default=0, db_index=True)
    active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ("sort_order", "name")
        verbose_name = "맛집"
        verbose_name_plural = "맛집"

    def __str__(self) -> str:
        return self.name


class Activity(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "진행 중"
        STOPPED = "stopped", "중단"
        COMPLETED = "completed", "완주"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    profile = models.ForeignKey(AnonymousProfile, on_delete=models.CASCADE, related_name="activities")
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="activities")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE, db_index=True)
    started_at = models.DateTimeField(default=timezone.now)
    start_verified_at = models.DateTimeField(null=True, blank=True)
    photo_verified_at = models.DateTimeField(null=True, blank=True)
    finish_verified_at = models.DateTimeField(null=True, blank=True)
    photo_content_type = models.CharField(max_length=100, blank=True)
    photo_size = models.PositiveBigIntegerField(null=True, blank=True)
    stopped_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-started_at",)
        verbose_name = "코스 활동"
        verbose_name_plural = "코스 활동"
        constraints = [
            models.UniqueConstraint(
                fields=("profile",),
                condition=Q(status="active"),
                name="uniq_active_activity_per_profile",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        status="completed",
                        completed_at__isnull=False,
                        start_verified_at__isnull=False,
                        photo_verified_at__isnull=False,
                        finish_verified_at__isnull=False,
                    )
                    | (Q(completed_at__isnull=True) & ~Q(status="completed"))
                ),
                name="activity_completed_state_is_valid",
            ),
        ]
        indexes = [
            models.Index(fields=("profile", "status")),
            models.Index(fields=("course", "status")),
        ]

    def __str__(self) -> str:
        return f"{self.profile} · {self.course} · {self.get_status_display()}"


class VerificationAttempt(models.Model):
    class Kind(models.TextChoices):
        START_LOCATION = "start_location", "출발 위치"
        PHOTO = "photo", "사진"
        FINISH_LOCATION = "finish_location", "도착 위치"

    class Result(models.TextChoices):
        SUCCESS = "success", "성공"
        FAILURE = "failure", "실패"
        CANCELLED = "cancelled", "취소"

    activity = models.ForeignKey(Activity, on_delete=models.CASCADE, related_name="verification_attempts")
    request_id = models.CharField(max_length=100, unique=True)
    payload_hash = models.CharField(max_length=64, blank=True)
    kind = models.CharField(max_length=20, choices=Kind.choices, db_index=True)
    result = models.CharField(max_length=12, choices=Result.choices, db_index=True)
    lat = models.FloatField(null=True, blank=True, validators=[validate_latitude])
    lng = models.FloatField(null=True, blank=True, validators=[validate_longitude])
    accuracy_m = models.FloatField(null=True, blank=True, validators=[MinValueValidator(0)])
    distance_m = models.FloatField(null=True, blank=True, validators=[MinValueValidator(0)])
    effective_radius_m = models.FloatField(null=True, blank=True, validators=[MinValueValidator(0)])
    target_lat = models.FloatField(null=True, blank=True, validators=[validate_latitude])
    target_lng = models.FloatField(null=True, blank=True, validators=[validate_longitude])
    photo_content_type = models.CharField(max_length=100, blank=True)
    photo_size = models.PositiveBigIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        verbose_name = "인증 시도"
        verbose_name_plural = "인증 시도"
        indexes = [
            models.Index(fields=("activity", "kind", "created_at")),
            models.Index(fields=("kind", "result", "created_at")),
        ]

    def __str__(self) -> str:
        return f"{self.activity_id} · {self.get_kind_display()} · {self.get_result_display()}"


class Completion(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    activity = models.OneToOneField(Activity, on_delete=models.CASCADE, related_name="completion")
    profile = models.ForeignKey(AnonymousProfile, on_delete=models.CASCADE, related_name="completions")
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="completions")
    course_name = models.CharField(max_length=120)
    distance = models.FloatField(validators=[MinValueValidator(0)])
    duration_ms = models.PositiveBigIntegerField()
    started_at = models.DateTimeField()
    completed_at = models.DateTimeField(db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-completed_at",)
        verbose_name = "완주 기록"
        verbose_name_plural = "완주 기록"
        constraints = [
            models.CheckConstraint(
                condition=Q(completed_at__gte=models.F("started_at")),
                name="completion_ends_after_start",
            )
        ]

    def __str__(self) -> str:
        return f"{self.profile} · {self.course_name}"


class Event(models.Model):
    class EventType(models.TextChoices):
        USER_REGISTERED = "user_registered", "최초 등록"
        USER_VISITED = "user_visited", "접속"
        COURSE_VIEWED = "course_viewed", "코스 상세 조회"
        COURSE_STARTED = "course_started", "코스 시작"
        START_VERIFIED = "start_verified", "출발 위치 인증"
        FINISH_VERIFIED = "finish_verified", "도착 위치 인증"
        PHOTO_VERIFIED = "photo_verified", "사진 인증"
        COURSE_COMPLETED = "course_completed", "코스 완주"
        COURSE_FLOW_STARTED = "course_flow_started", "클라이언트 코스 이용 시작"
        COURSE_FLOW_COMPLETED = "course_flow_completed", "클라이언트 코스 이용 완료"
        PAGE_VIEWED = "page_viewed", "화면 조회"
        RESTAURANT_IMPRESSION = "restaurant_impression", "맛집 노출"
        RESTAURANT_CLICKED = "restaurant_clicked", "맛집 보기"
        DIRECTIONS_CLICKED = "directions_clicked", "길찾기"
        GEOLOCATION_RESULT = "geolocation_result", "브라우저 위치 확인 결과"
        LOCATION_VERIFICATION_ATTEMPTED = "location_verification_attempted", "위치 인증 시도"
        ANALYTICS_DELIVERY_REPORT = "analytics_delivery_report", "분석 전송 결과"

    class Source(models.TextChoices):
        CLIENT = "client", "클라이언트"
        SERVER = "server", "서버"

    request_id = models.CharField(max_length=100, unique=True)
    payload_hash = models.CharField(max_length=64, blank=True)
    schema_version = models.PositiveSmallIntegerField(default=1)
    event_type = models.CharField(max_length=40, choices=EventType.choices, db_index=True)
    profile = models.ForeignKey(
        AnonymousProfile,
        on_delete=models.SET_NULL,
        related_name="events",
        null=True,
        blank=True,
    )
    anonymous_id = models.CharField(max_length=100, blank=True, db_index=True)
    nickname = models.CharField(max_length=30, blank=True)
    session_id = models.CharField(max_length=100, blank=True, db_index=True)
    journey_id = models.CharField(max_length=100, blank=True, db_index=True)
    activity_id = models.CharField(max_length=100, blank=True, db_index=True)
    app_version = models.CharField(max_length=40, blank=True, db_index=True)
    occurred_at = models.DateTimeField(db_index=True)
    received_at = models.DateTimeField(auto_now_add=True, db_index=True)
    data = models.JSONField(default=dict, blank=True, validators=[validate_event_data])
    course = models.ForeignKey(
        Course,
        on_delete=models.SET_NULL,
        related_name="events",
        null=True,
        blank=True,
    )
    restaurant = models.ForeignKey(
        Restaurant,
        on_delete=models.SET_NULL,
        related_name="events",
        null=True,
        blank=True,
    )
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.CLIENT, db_index=True)

    class Meta:
        ordering = ("-received_at",)
        verbose_name = "이벤트"
        verbose_name_plural = "이벤트"
        permissions = [
            ("view_analytics_dashboard", "집계 분석 대시보드를 볼 수 있음"),
        ]
        indexes = [
            models.Index(fields=("event_type", "received_at")),
            models.Index(fields=("profile", "received_at")),
            models.Index(fields=("course", "event_type")),
            models.Index(fields=("session_id", "received_at")),
            models.Index(fields=("activity_id", "event_type")),
            models.Index(fields=("journey_id", "event_type")),
        ]

    def __str__(self) -> str:
        return f"{self.get_event_type_display()} · {self.request_id}"
