"""Staff-only, aggregate analytics for the Hondigil operations dashboard.

The dashboard deliberately uses server-controlled timestamps (``received_at`` and
model timestamps) instead of client-supplied ``occurred_at`` values.  Only
aggregates are returned to the template; anonymous identifiers, nicknames,
coordinates, request IDs, and event payloads never enter the render context.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from django.contrib import admin
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import permission_required
from django.db.models import (
    BigIntegerField,
    Case,
    CharField,
    Count,
    Exists,
    F,
    OuterRef,
    Q,
    Sum,
    Value,
    When,
)
from django.db.models.functions import Cast, Concat, TruncDate
from django.http import HttpRequest, HttpResponse
from django.template.response import TemplateResponse
from django.utils import timezone
from django.utils.cache import patch_vary_headers
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .models import Activity, Course, Event
from .services import ANALYTICS_CONSENT_VERSION


DEFAULT_RANGE_DAYS = 30
MAX_RANGE_DAYS = 366
ABANDONED_AFTER = timedelta(hours=24)
MIN_DISPLAY_COHORT = 5

# These values intentionally do not depend on model TextChoices so the dashboard
# can be deployed before the ingestion migration that adds the new event choices.
PAGE_VIEWED = "page_viewed"
COURSE_FLOW_STARTED = "course_flow_started"
COURSE_FLOW_COMPLETED = "course_flow_completed"
GEOLOCATION_RESULT = "geolocation_result"
RESTAURANT_IMPRESSION = "restaurant_impression"
LOCATION_VERIFICATION_ATTEMPTED = "location_verification_attempted"
ANALYTICS_DELIVERY_REPORT = "analytics_delivery_report"


@dataclass(frozen=True)
class DateWindow:
    """Inclusive local dates with an exclusive timezone-aware upper bound."""

    start_date: date
    end_date: date
    start_at: datetime
    end_at: datetime


def _window(start_date: date, end_date: date) -> DateWindow:
    current_tz = timezone.get_current_timezone()
    start_at = timezone.make_aware(datetime.combine(start_date, time.min), current_tz)
    end_at = timezone.make_aware(
        datetime.combine(end_date + timedelta(days=1), time.min), current_tz
    )
    return DateWindow(start_date, end_date, start_at, end_at)


def _parse_iso_date(raw_value: str, fallback: date, label: str, errors: list[str]) -> date:
    if not raw_value:
        return fallback
    try:
        return date.fromisoformat(raw_value)
    except (TypeError, ValueError):
        errors.append(f"{label} 날짜 형식이 올바르지 않아 기본값을 사용했습니다.")
        return fallback


def parse_dashboard_filters(parameters: Any) -> tuple[DateWindow, Course | None, list[str]]:
    """Parse and strictly bound staff-supplied query-string filters."""

    errors: list[str] = []
    today = timezone.localdate()
    default_start = today - timedelta(days=DEFAULT_RANGE_DAYS - 1)
    end_date = _parse_iso_date(str(parameters.get("end", "")).strip(), today, "종료", errors)
    if end_date > today:
        errors.append("종료일은 오늘 이후일 수 없어 오늘로 조정했습니다.")
        end_date = today

    start_fallback = max(default_start, end_date - timedelta(days=DEFAULT_RANGE_DAYS - 1))
    start_date = _parse_iso_date(
        str(parameters.get("start", "")).strip(), start_fallback, "시작", errors
    )
    if start_date > end_date:
        errors.append("시작일이 종료일보다 늦어 종료일과 같게 조정했습니다.")
        start_date = end_date

    if (end_date - start_date).days + 1 > MAX_RANGE_DAYS:
        start_date = end_date - timedelta(days=MAX_RANGE_DAYS - 1)
        errors.append(f"조회 기간은 최대 {MAX_RANGE_DAYS}일로 제한됩니다.")

    course: Course | None = None
    course_id = str(parameters.get("course", "")).strip()
    if course_id:
        if len(course_id) > Course._meta.get_field("id").max_length:
            errors.append("코스 필터가 올바르지 않아 전체 코스를 표시합니다.")
        else:
            course = Course.objects.only("id", "name").filter(pk=course_id).first()
            if course is None:
                errors.append("선택한 코스를 찾을 수 없어 전체 코스를 표시합니다.")

    return _window(start_date, end_date), course, errors


def _rate(numerator: int, denominator: int) -> float | None:
    if denominator <= 0:
        return None
    return round((numerator / denominator) * 100, 1)


def _format_rate(value: float | None) -> str:
    return "—" if value is None else f"{value:.1f}%"


def _format_average(value: float | None) -> str:
    return "—" if value is None else f"{value:.2f}회"


def _private_value(value: str, denominator: int, numerator: int | None = None) -> str:
    """Suppress low-volume KPI values to reduce singling-out risk."""

    if 0 < denominator < MIN_DISPLAY_COHORT or (
        numerator is not None and 0 < numerator < MIN_DISPLAY_COHORT
    ):
        return "표본 부족"
    return value


def _private_fraction(numerator: int, denominator: int) -> str:
    if 0 < denominator < MIN_DISPLAY_COHORT:
        return f"표본 {MIN_DISPLAY_COHORT}명 미만"
    return f"{numerator} / {denominator}"


def _private_count(value: int) -> str:
    if 0 < value < MIN_DISPLAY_COHORT:
        return f"{MIN_DISPLAY_COHORT} 미만"
    return str(value)


def _private_count_for_cohort(value: int, cohort_users: int) -> str:
    if 0 < cohort_users < MIN_DISPLAY_COHORT:
        return f"{MIN_DISPLAY_COHORT}명 미만 표본"
    return str(value)


def _private_value_for_cohort(
    value: str,
    cohort_users: int,
    denominator: int,
    numerator: int | None = None,
) -> str:
    if 0 < cohort_users < MIN_DISPLAY_COHORT:
        return "표본 부족"
    return _private_value(value, denominator, numerator)


def _identified_events(queryset):
    """Annotate a non-PII, query-local identity key for aggregate counting only."""

    queryset = queryset.filter(Q(profile_id__isnull=False) | ~Q(anonymous_id=""))
    identity = Case(
        When(
            profile_id__isnull=False,
            then=Concat(Value("profile:"), Cast("profile_id", output_field=CharField())),
        ),
        default=Concat(Value("anonymous:"), F("anonymous_id")),
        output_field=CharField(),
    )
    return queryset.order_by().annotate(analytics_identity=identity)


def _unique_event_users(queryset) -> int:
    return _identified_events(queryset).values("analytics_identity").distinct().count()


def _repeat_event_users(queryset) -> int:
    current_tz = timezone.get_current_timezone()
    return (
        _identified_events(queryset)
        .annotate(visit_day=TruncDate("received_at", tzinfo=current_tz))
        .values("analytics_identity")
        .annotate(visit_days=Count("visit_day", distinct=True))
        .filter(visit_days__gte=2)
        .count()
    )


def _course_event_queryset(queryset, course: Course | None):
    return queryset.filter(course=course) if course is not None else queryset


def _restaurant_event_queryset(queryset, course: Course | None):
    if course is None:
        return queryset
    # Use the event's explicit course context. A restaurant can belong to more
    # than one course, so filtering through the M2M relation would misattribute
    # clicks that originated from another course.
    return queryset.filter(course=course)


def _metric_card(
    key: str,
    label: str,
    value: str,
    numerator: int,
    denominator: int,
    help_text: str,
    *,
    apply_privacy_threshold: bool = True,
    privacy_cohort: int | None = None,
    fraction: str | None = None,
) -> dict[str, Any]:
    if apply_privacy_threshold:
        cohort_users = denominator if privacy_cohort is None else privacy_cohort
        value = (
            "표본 부족"
            if 0 < cohort_users < MIN_DISPLAY_COHORT
            else _private_value(value, denominator, numerator)
        )
        display_fraction = (
            f"표본 {MIN_DISPLAY_COHORT}명 미만"
            if value == "표본 부족"
            else _private_fraction(numerator, denominator)
        )
    else:
        display_fraction = f"{numerator} / {denominator}"
    resolved_fraction = (
        display_fraction
        if apply_privacy_threshold and value == "표본 부족"
        else (fraction or display_fraction)
    )
    return {
        "key": key,
        "label": label,
        "value": value,
        "fraction": resolved_fraction,
        "help": help_text,
    }


def build_dashboard_context(
    start_date: date,
    end_date: date,
    course: Course | None = None,
) -> dict[str, Any]:
    """Build aggregate-only KPI, funnel, trend, and per-course context."""

    window = _window(start_date, end_date)
    current_tz = timezone.get_current_timezone()
    events = Event.objects.filter(
        received_at__gte=window.start_at,
        received_at__lt=window.end_at,
        profile__analytics_consent_version=ANALYTICS_CONSENT_VERSION,
        profile__analytics_consent_granted_at__isnull=False,
    ).filter(
        received_at__gte=F("profile__analytics_consent_granted_at")
    ).order_by()

    # A client can submit USER_VISITED through the generic event endpoint.  Only
    # the server-created session event is authoritative enough for denominators.
    visits = events.filter(
        event_type=Event.EventType.USER_VISITED,
        source=Event.Source.SERVER,
    )
    detail_views = _course_event_queryset(
        events.filter(
            event_type=Event.EventType.COURSE_VIEWED,
            source=Event.Source.CLIENT,
        ),
        course,
    )
    start_pages = _course_event_queryset(
        events.filter(
            event_type=COURSE_FLOW_STARTED,
            data__mode="gps",
            source=Event.Source.CLIENT,
        ),
        course,
    )
    completion_pages = _course_event_queryset(
        events.filter(
            event_type=COURSE_FLOW_COMPLETED,
            data__mode="gps",
            source=Event.Source.CLIENT,
        ),
        course,
    )
    room_views = events.filter(
        event_type=PAGE_VIEWED,
        data__page__in=("room", "my_room", "my-jeju-room", "my_jeju_room"),
        source=Event.Source.CLIENT,
    )
    restaurant_impressions = _restaurant_event_queryset(
        events.filter(
            event_type=RESTAURANT_IMPRESSION,
            source=Event.Source.CLIENT,
        ),
        course,
    )
    restaurant_clicks = _restaurant_event_queryset(
        events.filter(
            event_type=Event.EventType.RESTAURANT_CLICKED,
            source=Event.Source.CLIENT,
        ),
        course,
    )
    directions_clicks = _restaurant_event_queryset(
        events.filter(
            event_type=Event.EventType.DIRECTIONS_CLICKED,
            source=Event.Source.CLIENT,
        ),
        course,
    )

    activities = Activity.objects.filter(
        started_at__gte=window.start_at,
        started_at__lt=window.end_at,
        profile__analytics_consent_version=ANALYTICS_CONSENT_VERSION,
        profile__analytics_consent_granted_at__isnull=False,
    ).filter(
        started_at__gte=F("profile__analytics_consent_granted_at")
    ).order_by()
    if course is not None:
        activities = activities.filter(course=course)

    visitor_users = _unique_event_users(visits)
    detail_users = _unique_event_users(detail_views)
    starter_users = _unique_event_users(start_pages)
    completed_users = _unique_event_users(completion_pages)
    start_page_count = start_pages.count()

    stale_cutoff = min(window.end_at, timezone.now() - ABANDONED_AFTER)
    authoritative_interrupted_filter = Q(status=Activity.Status.STOPPED) | Q(
        status=Activity.Status.ACTIVE,
        started_at__lt=stale_cutoff,
    )
    authoritative_activity_count = activities.count()
    authoritative_user_count = activities.values("profile_id").distinct().count()
    authoritative_completed_count = activities.filter(
        status=Activity.Status.COMPLETED
    ).count()
    authoritative_interrupted_count = activities.filter(
        authoritative_interrupted_filter
    ).count()

    # Client journey IDs are random correlation values, never server Activity
    # identifiers. They prevent direct hash navigation and repeated use of the
    # same course in one browser session from being merged into one journey.
    mature_starts = (
        start_pages.filter(received_at__lt=stale_cutoff, course_id__isnull=False)
        .exclude(journey_id="")
        .order_by()
    )
    completion_candidates = (
        Event.objects.filter(
            event_type=COURSE_FLOW_COMPLETED,
            data__mode="gps",
            source=Event.Source.CLIENT,
            profile__analytics_consent_version=ANALYTICS_CONSENT_VERSION,
            profile__analytics_consent_granted_at__isnull=False,
        )
        .filter(received_at__gte=F("profile__analytics_consent_granted_at"))
        .exclude(journey_id="")
        .filter(course_id__isnull=False)
        .order_by()
    )
    if course is not None:
        completion_candidates = completion_candidates.filter(course=course)
    matching_completion = completion_candidates.filter(
        profile_id=OuterRef("profile_id"),
        journey_id=OuterRef("journey_id"),
        course_id=OuterRef("course_id"),
        received_at__gte=OuterRef("received_at"),
    )
    journey_key = Concat(
        Cast("profile_id", output_field=CharField()),
        Value("\x1f"),
        F("journey_id"),
        Value("\x1f"),
        Cast("course_id", output_field=CharField()),
        output_field=CharField(),
    )
    mature_journeys = mature_starts.annotate(
        has_completion=Exists(matching_completion),
        journey_key=journey_key,
    )
    mature_started_count = (
        mature_journeys.values("journey_key").distinct().count()
    )
    mature_user_count = _unique_event_users(mature_starts)
    interrupted_journeys = mature_journeys.filter(has_completion=False)
    interrupted_count = (
        interrupted_journeys.values("journey_key").distinct().count()
    )

    server_location_attempts = _course_event_queryset(
        events.filter(
            event_type=LOCATION_VERIFICATION_ATTEMPTED,
            source=Event.Source.SERVER,
        ),
        course,
    )
    server_location_attempt_count = server_location_attempts.count()
    server_location_success_count = server_location_attempts.filter(
        data__result="success"
    ).count()
    server_location_user_count = _unique_event_users(server_location_attempts)

    browser_location_attempts = _course_event_queryset(
        events.filter(
            event_type=GEOLOCATION_RESULT,
            source=Event.Source.CLIENT,
        ),
        course,
    )
    browser_location_attempt_count = browser_location_attempts.count()
    browser_location_success_count = browser_location_attempts.filter(
        data__result="success"
    ).count()
    browser_location_user_count = _unique_event_users(browser_location_attempts)

    impression_users = _unique_event_users(restaurant_impressions)
    restaurant_click_users = _unique_event_users(restaurant_clicks)
    directions_click_users = _unique_event_users(directions_clicks)
    room_users = _unique_event_users(room_views)
    repeat_users = _repeat_event_users(visits)

    client_events = events.filter(source=Event.Source.CLIENT)
    client_event_count = client_events.count()
    client_event_user_count = _unique_event_users(client_events)
    valid_client_event_count = (
        client_events.filter(profile_id__isnull=False, schema_version=1)
        .exclude(anonymous_id="")
        .exclude(payload_hash="")
        .count()
    )
    delivery_reports = (
        client_events.filter(
            event_type=ANALYTICS_DELIVERY_REPORT,
            profile_id__isnull=False,
            schema_version=1,
        )
        .exclude(session_id="")
        .exclude(payload_hash="")
    )
    delivery_report_user_count = _unique_event_users(delivery_reports)
    delivery_totals = delivery_reports.aggregate(
        generated=Sum(Cast("data__generatedCount", output_field=BigIntegerField())),
        acknowledged=Sum(
            Cast("data__acknowledgedCount", output_field=BigIntegerField())
        ),
        rejected=Sum(Cast("data__rejectedCount", output_field=BigIntegerField())),
        dropped=Sum(Cast("data__droppedCount", output_field=BigIntegerField())),
    )
    delivery_generated = int(delivery_totals["generated"] or 0)
    delivery_acknowledged = int(delivery_totals["acknowledged"] or 0)
    delivery_rejected = int(delivery_totals["rejected"] or 0)
    delivery_dropped = int(delivery_totals["dropped"] or 0)
    # queueDepth is carried into the next report by the browser, so summing raw
    # generatedCount would count pending items twice. Resolved outcomes are
    # non-overlapping after a successful report acknowledgement.
    delivery_resolved = (
        delivery_acknowledged + delivery_rejected + delivery_dropped
    )
    latest_queue_depth = (
        delivery_reports.order_by("-received_at")
        .values_list("data__queueDepth", flat=True)
        .first()
    )
    if not isinstance(latest_queue_depth, int) or isinstance(latest_queue_depth, bool):
        latest_queue_depth = 0

    metrics: dict[str, float | int | None] = {
        "course_detail_view_rate": _rate(detail_users, visitor_users),
        "course_start_rate": _rate(starter_users, detail_users),
        "course_completion_rate": _rate(completed_users, starter_users),
        "location_verification_success_rate": _rate(
            server_location_success_count, server_location_attempt_count
        ),
        "gps_acquisition_success_rate": _rate(
            browser_location_success_count, browser_location_attempt_count
        ),
        "restaurant_click_rate": _rate(restaurant_click_users, impression_users),
        "directions_click_rate": _rate(directions_click_users, restaurant_click_users),
        "room_visit_rate": _rate(room_users, visitor_users),
        "repeat_visit_rate": _rate(repeat_users, visitor_users),
        "average_course_uses": (
            round(start_page_count / visitor_users, 2) if visitor_users else None
        ),
        "course_interruption_rate": _rate(
            interrupted_count, mature_started_count
        ),
        "data_collection_success_rate": _rate(
            delivery_acknowledged, delivery_resolved
        ),
        "data_storage_integrity_rate": _rate(
            valid_client_event_count, client_event_count
        ),
    }

    cards = [
        _metric_card(
            "course_detail_view_rate",
            "코스 상세 조회율",
            _format_rate(metrics["course_detail_view_rate"]),
            detail_users,
            visitor_users,
            "상세 조회 사용자 ÷ 방문 사용자",
        ),
        _metric_card(
            "course_start_rate",
            "코스 시작률",
            _format_rate(metrics["course_start_rate"]),
            starter_users,
            detail_users,
            "코스 시작 사용자 ÷ 상세 조회 사용자",
        ),
        _metric_card(
            "course_completion_rate",
            "코스 완주율",
            _format_rate(metrics["course_completion_rate"]),
            completed_users,
            starter_users,
            "실제 GPS 이용 완료 사용자 ÷ 실제 GPS 이용 시작 사용자",
        ),
        _metric_card(
            "location_verification_success_rate",
            "서버 위치 인증 성공률",
            _format_rate(metrics["location_verification_success_rate"]),
            server_location_success_count,
            server_location_attempt_count,
            "서버 시작·도착 위치 인증 성공 시도 ÷ 전체 시도",
            privacy_cohort=server_location_user_count,
        ),
        _metric_card(
            "gps_acquisition_success_rate",
            "브라우저 GPS 획득률",
            _format_rate(metrics["gps_acquisition_success_rate"]),
            browser_location_success_count,
            browser_location_attempt_count,
            "브라우저 최초 좌표 획득 성공 ÷ GPS 결과(좌표는 수집하지 않음)",
            privacy_cohort=browser_location_user_count,
        ),
        _metric_card(
            "restaurant_click_rate",
            "맛집 클릭률",
            _format_rate(metrics["restaurant_click_rate"]),
            restaurant_click_users,
            impression_users,
            "맛집 클릭 사용자 ÷ 맛집 카드 노출 사용자",
        ),
        _metric_card(
            "directions_click_rate",
            "길찾기 클릭률",
            _format_rate(metrics["directions_click_rate"]),
            directions_click_users,
            restaurant_click_users,
            "길찾기 클릭 사용자 ÷ 맛집 클릭 사용자",
        ),
        _metric_card(
            "room_visit_rate",
            "나의 제주방 방문률",
            _format_rate(metrics["room_visit_rate"]),
            room_users,
            visitor_users,
            "나의 제주방 방문 사용자 ÷ 방문 사용자",
        ),
        _metric_card(
            "repeat_visit_rate",
            "재방문율",
            _format_rate(metrics["repeat_visit_rate"]),
            repeat_users,
            visitor_users,
            "선택 기간 중 서로 다른 날에 2회 이상 방문한 사용자",
        ),
        _metric_card(
            "average_course_uses",
            "사용자별 평균 코스 이용 횟수",
            _format_average(metrics["average_course_uses"]),
            start_page_count,
            visitor_users,
            "실제 GPS 코스 시작 건수 ÷ 방문 사용자",
        ),
        _metric_card(
            "course_interruption_rate",
            "코스 진행 중 중단률",
            _format_rate(metrics["course_interruption_rate"]),
            interrupted_count,
            mature_started_count,
            "24시간이 지난 실제 GPS 여정 중 같은 journeyId의 완료가 없는 비율",
            privacy_cohort=mature_user_count,
        ),
        _metric_card(
            "data_collection_success_rate",
            "관리자 데이터 수집 성공률",
            _format_rate(metrics["data_collection_success_rate"]),
            delivery_acknowledged,
            delivery_resolved,
            "브라우저 전송 확인 건수 ÷ 처리 완료 건수(대기열 제외)",
            privacy_cohort=delivery_report_user_count,
            fraction=(
                f"{delivery_acknowledged} / {delivery_resolved}"
                if delivery_resolved and delivery_report_user_count >= MIN_DISPLAY_COHORT
                else f"표본 {MIN_DISPLAY_COHORT}명 미만"
                if delivery_report_user_count
                else "측정 준비 중"
            ),
        ),
    ]

    funnel_counts = [
        ("방문", visitor_users),
        ("코스 상세 조회", detail_users),
        ("코스 시작", starter_users),
        ("완주", completed_users),
    ]
    funnel = []
    previous: int | None = None
    for label, count in funnel_counts:
        funnel.append(
            {
                "label": label,
                "count": count,
                "display_count": _private_count(count),
                "progress_count": count if count >= MIN_DISPLAY_COHORT else 0,
                "previous_rate": _private_value(
                    _format_rate(_rate(count, previous)), previous or 0, count
                )
                if previous is not None
                else "기준",
            }
        )
        previous = count

    days: dict[date, dict[str, Any]] = {}
    cursor = start_date
    while cursor <= end_date:
        days[cursor] = {
            "date": cursor,
            "visits": 0,
            "detail_views": 0,
            "starts": 0,
            "completions": 0,
            "users": 0,
        }
        cursor += timedelta(days=1)

    course_view_filter = Q(
        event_type=Event.EventType.COURSE_VIEWED,
        source=Event.Source.CLIENT,
    )
    start_page_filter = Q(
        event_type=COURSE_FLOW_STARTED,
        data__mode="gps",
        source=Event.Source.CLIENT,
    )
    completion_page_filter = Q(
        event_type=COURSE_FLOW_COMPLETED,
        data__mode="gps",
        source=Event.Source.CLIENT,
    )
    if course is not None:
        course_view_filter &= Q(course=course)
        start_page_filter &= Q(course=course)
        completion_page_filter &= Q(course=course)
    event_trend = (
        events.annotate(day=TruncDate("received_at", tzinfo=current_tz))
        .values("day")
        .annotate(
            visits=Count(
                "profile_id",
                distinct=True,
                filter=Q(
                    event_type=Event.EventType.USER_VISITED,
                    source=Event.Source.SERVER,
                ),
            ),
            detail_views=Count("profile_id", distinct=True, filter=course_view_filter),
            starts=Count("profile_id", distinct=True, filter=start_page_filter),
            completions=Count("profile_id", distinct=True, filter=completion_page_filter),
            users=Count("profile_id", distinct=True),
        )
        .order_by("day")
    )
    for row in event_trend:
        if row["day"] in days:
            days[row["day"]]["visits"] = row["visits"]
            days[row["day"]]["detail_views"] = row["detail_views"]
            days[row["day"]]["starts"] = row["starts"]
            days[row["day"]]["completions"] = row["completions"]
            days[row["day"]]["users"] = row["users"]

    trend = list(days.values())
    for row in trend:
        row["total"] = (
            row["visits"] + row["detail_views"] + row["starts"] + row["completions"]
        )
        row["display_visits"] = _private_count_for_cohort(row["visits"], row["users"])
        row["display_detail_views"] = _private_count_for_cohort(row["detail_views"], row["users"])
        row["display_starts"] = _private_count_for_cohort(row["starts"], row["users"])
        row["display_completions"] = _private_count_for_cohort(row["completions"], row["users"])
        row["progress_total"] = row["total"] if row["users"] >= MIN_DISPLAY_COHORT else 0
        row["display_total"] = _private_count_for_cohort(row["total"], row["users"])

    course_queryset = Course.objects.order_by("sort_order", "name")
    if course is not None:
        course_queryset = course_queryset.filter(pk=course.pk)
    course_kpi_filter = (
        Q(event_type=Event.EventType.COURSE_VIEWED)
        | Q(event_type=COURSE_FLOW_STARTED, data__mode="gps")
        | Q(event_type=COURSE_FLOW_COMPLETED, data__mode="gps")
    )
    event_stats_by_course = {
        row["course_id"]: row
        for row in (
            events.filter(source=Event.Source.CLIENT, course_id__isnull=False)
            .values("course_id")
            .annotate(
                detail_views=Count(
                    "profile_id",
                    distinct=True,
                    filter=Q(event_type=Event.EventType.COURSE_VIEWED),
                ),
                starts=Count(
                    "profile_id",
                    distinct=True,
                    filter=Q(
                        event_type=COURSE_FLOW_STARTED,
                        data__mode="gps",
                    ),
                ),
                completed=Count(
                    "profile_id",
                    distinct=True,
                    filter=Q(
                        event_type=COURSE_FLOW_COMPLETED,
                        data__mode="gps",
                    ),
                ),
                users=Count("profile_id", distinct=True, filter=course_kpi_filter),
            )
        )
    }
    mature_by_course = {
        row["course_id"]: row["count"]
        for row in mature_journeys.values("course_id").annotate(
            count=Count("journey_key", distinct=True)
        )
    }
    interrupted_by_course = {
        row["course_id"]: row["count"]
        for row in interrupted_journeys.values("course_id").annotate(
            count=Count("journey_key", distinct=True)
        )
    }
    course_stats = []
    for course_row in course_queryset.values("id", "name"):
        event_row = event_stats_by_course.get(course_row["id"], {})
        row = {
            **course_row,
            "detail_views": event_row.get("detail_views", 0),
            "starts": event_row.get("starts", 0),
            "completed": event_row.get("completed", 0),
            "mature_starts": mature_by_course.get(course_row["id"], 0),
            "interrupted": interrupted_by_course.get(course_row["id"], 0),
            "users": event_row.get("users", 0),
        }
        course_stats.append(
            {
                **row,
                "display_detail_views": _private_count_for_cohort(row["detail_views"], row["users"]),
                "display_starts": _private_count_for_cohort(row["starts"], row["users"]),
                "display_completed": _private_count_for_cohort(row["completed"], row["users"]),
                "start_rate": _private_value_for_cohort(
                    _format_rate(_rate(row["starts"], row["detail_views"])),
                    row["users"],
                    row["detail_views"],
                    row["starts"],
                ),
                "completion_rate": _private_value_for_cohort(
                    _format_rate(_rate(row["completed"], row["starts"])),
                    row["users"],
                    row["starts"],
                    row["completed"],
                ),
                "interruption_rate": _private_value_for_cohort(
                    _format_rate(
                        _rate(row["interrupted"], row["mature_starts"])
                    ),
                    row["users"],
                    row["mature_starts"],
                    row["interrupted"],
                ),
            }
        )

    return {
        "window": window,
        "metrics": metrics,
        "cards": cards,
        "funnel": funnel,
        "funnel_max": max((item["progress_count"] for item in funnel), default=0) or 1,
        "trend": trend,
        "trend_max": max((item["progress_total"] for item in trend), default=0) or 1,
        "course_stats": course_stats,
        "selected_course": course,
        "client_event_count": client_event_count,
        "valid_client_event_count": valid_client_event_count,
        "display_client_event_count": _private_count_for_cohort(client_event_count, client_event_user_count),
        "display_valid_client_event_count": _private_count_for_cohort(valid_client_event_count, client_event_user_count),
        "storage_integrity_rate": _private_value_for_cohort(
            _format_rate(metrics["data_storage_integrity_rate"]),
            client_event_user_count,
            client_event_count,
            valid_client_event_count,
        ),
        "location_event_type_ready": events.filter(
            event_type__in=(GEOLOCATION_RESULT, LOCATION_VERIFICATION_ATTEMPTED)
        ).values("profile_id").distinct().count() >= MIN_DISPLAY_COHORT,
        "browser_location_attempt_count": browser_location_attempt_count,
        "browser_location_success_count": browser_location_success_count,
        "server_location_attempt_count": server_location_attempt_count,
        "server_location_success_count": server_location_success_count,
        "delivery_report_count": delivery_reports.count(),
        "display_delivery_report_count": _private_count_for_cohort(delivery_reports.count(), delivery_report_user_count),
        "delivery_generated": delivery_generated,
        "delivery_acknowledged": delivery_acknowledged,
        "delivery_resolved": delivery_resolved,
        "delivery_rejected": delivery_rejected,
        "delivery_dropped": delivery_dropped,
        "latest_queue_depth": latest_queue_depth,
        "display_delivery_rejected": _private_count_for_cohort(delivery_rejected, delivery_report_user_count),
        "display_delivery_dropped": _private_count_for_cohort(delivery_dropped, delivery_report_user_count),
        "display_latest_queue_depth": _private_count_for_cohort(latest_queue_depth, delivery_report_user_count),
        "mature_started_count": mature_started_count,
        "authoritative_activity_count": authoritative_activity_count,
        "authoritative_completed_count": authoritative_completed_count,
        "authoritative_interrupted_count": authoritative_interrupted_count,
        "display_authoritative_activity_count": _private_count_for_cohort(
            authoritative_activity_count, authoritative_user_count
        ),
        "display_authoritative_completed_count": _private_count_for_cohort(
            authoritative_completed_count, authoritative_user_count
        ),
        "display_authoritative_interrupted_count": _private_count_for_cohort(
            authoritative_interrupted_count, authoritative_user_count
        ),
    }


@never_cache
@staff_member_required
@permission_required("api.view_analytics_dashboard", raise_exception=True)
@require_GET
def analytics_dashboard(request: HttpRequest) -> HttpResponse:
    """Render the aggregate dashboard for active staff users only."""

    window, selected_course, filter_errors = parse_dashboard_filters(request.GET)
    context = admin.site.each_context(request)
    context.update(
        build_dashboard_context(window.start_date, window.end_date, selected_course)
    )
    context.update(
        {
            "title": "혼디길 KPI 대시보드",
            "filter_errors": filter_errors,
            "courses": Course.objects.only("id", "name").order_by("sort_order", "name"),
            "generated_at": timezone.localtime(),
            "max_range_days": MAX_RANGE_DAYS,
        }
    )
    response = TemplateResponse(request, "admin/analytics_dashboard.html", context)

    # This page contains operational aggregates and must not be cached, embedded,
    # or allowed to request user sensors even if a future template changes.
    response["Cache-Control"] = "private, no-store, no-cache, max-age=0, must-revalidate"
    response["Pragma"] = "no-cache"
    response["Referrer-Policy"] = "no-referrer"
    response["Content-Security-Policy"] = (
        "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; "
        "form-action 'self'; img-src 'self' data:; style-src 'self'; "
        "script-src 'self'; object-src 'none'"
    )
    response["Permissions-Policy"] = "camera=(), geolocation=(), microphone=()"
    response["X-Frame-Options"] = "DENY"
    patch_vary_headers(response, ("Cookie",))
    return response
