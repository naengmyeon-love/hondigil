"""Security and calculation tests for the aggregate staff KPI dashboard."""

from __future__ import annotations

import uuid
from datetime import timedelta

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase, override_settings
from django.urls import path
from django.utils import timezone

from .analytics import MAX_RANGE_DAYS, analytics_dashboard, build_dashboard_context
from .models import (
    Activity,
    AnonymousProfile,
    Completion,
    Course,
    Event,
    Restaurant,
)


# Keep these tests independent of the project's integration hook.  Production
# must place the same analytics route before ``admin.site.urls``.
urlpatterns = [
    path("admin/analytics/", analytics_dashboard, name="analytics-dashboard"),
    path("admin/", admin.site.urls),
]


def create_course(course_id: str = "test-course", name: str = "테스트 코스") -> Course:
    return Course.objects.create(
        id=course_id,
        name=name,
        type=Course.Type.WALK,
        type_label="걷기",
        distance=3.2,
        duration_min=60,
        difficulty="쉬움",
        region="제주",
        description="집계 테스트용 코스",
        image="https://example.com/course.jpg",
        image_alt="테스트 코스",
        start_name="출발",
        end_name="도착",
        start_lat=33.4,
        start_lng=126.5,
        end_lat=33.41,
        end_lng=126.51,
        route=[[33.4, 126.5], [33.41, 126.51]],
        caution="안전 유의",
        supplies=["물"],
    )


@override_settings(
    ROOT_URLCONF=__name__,
    CORS_ALLOWED_ORIGINS=["https://hondigil.com"],
    CORS_URLS_REGEX=r"^/api/v1/",
)
class AnalyticsDashboardAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        user_model = get_user_model()
        cls.regular_user = user_model.objects.create_user(
            username="regular-dashboard-user", password="test-password"
        )
        cls.staff_user = user_model.objects.create_user(
            username="staff-dashboard-user",
            password="test-password",
            is_staff=True,
        )
        cls.staff_user.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="api",
                codename="view_analytics_dashboard",
            )
        )
        cls.staff_without_permission = user_model.objects.create_user(
            username="staff-without-dashboard-permission",
            password="test-password",
            is_staff=True,
        )
        cls.superuser = user_model.objects.create_superuser(
            username="raw-event-superuser",
            password="test-password",
            email="admin@example.com",
        )

    def test_anonymous_and_non_staff_users_cannot_access_dashboard(self):
        anonymous = self.client.get("/admin/analytics/")
        self.assertEqual(anonymous.status_code, 302)
        self.assertIn("/admin/login/", anonymous.headers["Location"])

        self.client.force_login(self.regular_user)
        non_staff = self.client.get("/admin/analytics/")
        self.assertEqual(non_staff.status_code, 302)
        self.assertIn("/admin/login/", non_staff.headers["Location"])

        self.client.force_login(self.staff_without_permission)
        unauthorized_staff = self.client.get("/admin/analytics/")
        self.assertEqual(unauthorized_staff.status_code, 403)

    def test_staff_response_is_not_cacheable_embeddable_or_cors_readable(self):
        self.client.force_login(self.staff_user)
        response = self.client.get(
            "/admin/analytics/", HTTP_ORIGIN="https://hondigil.com"
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(response.headers["X-Frame-Options"], "DENY")
        self.assertIn("frame-ancestors 'none'", response.headers["Content-Security-Policy"])
        self.assertIn("geolocation=()", response.headers["Permissions-Policy"])
        self.assertNotIn("Access-Control-Allow-Origin", response.headers)

    def test_dashboard_permission_does_not_grant_raw_event_access(self):
        self.client.force_login(self.staff_user)
        denied = self.client.get("/admin/api/event/")
        self.assertEqual(denied.status_code, 403)

        self.client.force_login(self.superuser)
        allowed = self.client.get("/admin/api/event/")
        self.assertEqual(allowed.status_code, 200)

    def test_dashboard_does_not_render_identifiers_or_low_volume_exact_values(self):
        course = create_course()
        profile = AnonymousProfile.objects.create(
            nickname="비공개닉네임",
            analytics_consent_version=1,
            analytics_consent_granted_at=timezone.now(),
        )
        Event.objects.create(
            request_id="private-event",
            payload_hash="a" * 64,
            event_type=Event.EventType.COURSE_VIEWED,
            profile=profile,
            anonymous_id=profile.anonymous_id,
            nickname=profile.nickname,
            occurred_at=timezone.now(),
            course=course,
            source=Event.Source.CLIENT,
        )

        self.client.force_login(self.staff_user)
        response = self.client.get("/admin/analytics/")
        body = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertNotIn(str(profile.pk), body)
        self.assertNotIn(profile.anonymous_id, body)
        self.assertNotIn(profile.nickname, body)
        self.assertIn("표본 부족", body)

    def test_one_user_with_many_events_still_has_all_granular_kpis_suppressed(self):
        """Event volume must never substitute for the five-user privacy cohort."""

        course = create_course("privacy-course", "프라이버시 코스")
        now = timezone.now()
        profile = AnonymousProfile.objects.create(
            nickname="",
            analytics_consent_version=1,
            analytics_consent_granted_at=now - timedelta(days=10),
        )

        def add_event(
            event_type: str,
            *,
            source: str = Event.Source.CLIENT,
            days_ago: int = 2,
            data: dict | None = None,
            journey_id: str = "",
        ) -> None:
            received_at = now - timedelta(days=days_ago)
            event = Event.objects.create(
                request_id=f"privacy_{uuid.uuid4()}",
                payload_hash="c" * 64 if source == Event.Source.CLIENT else "",
                event_type=event_type,
                profile=profile,
                anonymous_id=profile.anonymous_id,
                nickname="",
                session_id="privacy_session",
                journey_id=journey_id,
                occurred_at=received_at,
                source=source,
                course=course,
                data=data or {},
            )
            Event.objects.filter(pk=event.pk).update(received_at=received_at)

        add_event(Event.EventType.USER_VISITED, source=Event.Source.SERVER)
        add_event(Event.EventType.COURSE_VIEWED)
        add_event(
            Event.EventType.COURSE_FLOW_STARTED,
            data={"courseId": course.pk, "mode": "gps"},
            journey_id="privacy_completed_journey",
        )
        add_event(
            Event.EventType.COURSE_FLOW_COMPLETED,
            days_ago=1,
            data={"courseId": course.pk, "mode": "gps"},
            journey_id="privacy_completed_journey",
        )
        add_event(
            Event.EventType.COURSE_FLOW_STARTED,
            data={"courseId": course.pk, "mode": "gps"},
            journey_id="privacy_interrupted_journey",
        )
        for result in ("success", "success", "success", "failure"):
            add_event(
                Event.EventType.LOCATION_VERIFICATION_ATTEMPTED,
                source=Event.Source.SERVER,
                data={"courseId": course.pk, "result": result},
            )
        for result in (
            "success",
            "success",
            "permission_denied",
            "position_unavailable",
        ):
            add_event(
                Event.EventType.GEOLOCATION_RESULT,
                data={"courseId": course.pk, "result": result},
            )

        self.client.force_login(self.staff_user)
        response = self.client.get(
            "/admin/analytics/",
            {
                "start": (timezone.localdate(now) - timedelta(days=3)).isoformat(),
                "end": timezone.localdate(now).isoformat(),
                "course": course.pk,
            },
        )

        self.assertEqual(response.status_code, 200)
        cards = {card["key"]: card for card in response.context["cards"]}
        for key in (
            "course_detail_view_rate",
            "course_start_rate",
            "course_completion_rate",
            "location_verification_success_rate",
            "gps_acquisition_success_rate",
            "course_interruption_rate",
        ):
            self.assertEqual(cards[key]["value"], "표본 부족")
            self.assertEqual(cards[key]["fraction"], "표본 5명 미만")

        course_row = response.context["course_stats"][0]
        self.assertEqual(course_row["display_detail_views"], "5명 미만 표본")
        self.assertEqual(course_row["display_starts"], "5명 미만 표본")
        self.assertEqual(course_row["display_completed"], "5명 미만 표본")
        self.assertEqual(course_row["start_rate"], "표본 부족")
        self.assertEqual(course_row["completion_rate"], "표본 부족")
        self.assertEqual(course_row["interruption_rate"], "표본 부족")

        event_day = timezone.localdate(now - timedelta(days=2))
        trend_row = next(
            row for row in response.context["trend"] if row["date"] == event_day
        )
        for key in (
            "display_visits",
            "display_detail_views",
            "display_starts",
            "display_completions",
            "display_total",
        ):
            self.assertEqual(trend_row[key], "5명 미만 표본")
        self.assertEqual(trend_row["progress_total"], 0)

        body = response.content.decode()
        self.assertIn("표본 부족", body)
        self.assertNotIn("3 / 4", body)
        self.assertNotIn("2 / 4", body)

    def test_query_filters_are_bounded_and_invalid_course_is_not_interpolated(self):
        self.client.force_login(self.staff_user)
        today = timezone.localdate()
        very_old = today - timedelta(days=MAX_RANGE_DAYS + 50)
        response = self.client.get(
            "/admin/analytics/",
            {
                "start": very_old.isoformat(),
                "end": today.isoformat(),
                "course": "x" * 500,
            },
        )

        self.assertEqual(response.status_code, 200)
        window = response.context["window"]
        self.assertEqual((window.end_date - window.start_date).days + 1, MAX_RANGE_DAYS)
        self.assertIsNone(response.context["selected_course"])
        self.assertGreaterEqual(len(response.context["filter_errors"]), 2)


class AnalyticsCalculationTests(TestCase):
    def setUp(self):
        self.course = create_course()
        self.restaurant = Restaurant.objects.create(
            id="test-restaurant",
            name="테스트 식당",
            category="한식",
            distance="100m",
            hours="09:00-18:00",
            description="집계 테스트용 식당",
            menu="국수",
            query="테스트 식당",
            lat=33.4,
            lng=126.5,
        )
        self.restaurant.courses.add(self.course)
        self.now = timezone.now()
        consent_at = self.now - timedelta(days=10)
        self.profile_one = AnonymousProfile.objects.create(
            nickname="하나",
            analytics_consent_version=1,
            analytics_consent_granted_at=consent_at,
        )
        self.profile_two = AnonymousProfile.objects.create(
            nickname="둘",
            analytics_consent_version=1,
            analytics_consent_granted_at=consent_at,
        )
        self.profile_forged = AnonymousProfile.objects.create(
            nickname="위조",
            analytics_consent_version=1,
            analytics_consent_granted_at=consent_at,
        )
        self.start_date = timezone.localdate(self.now) - timedelta(days=6)
        self.end_date = timezone.localdate(self.now)

    def event(
        self,
        event_type: str,
        profile: AnonymousProfile,
        *,
        days_ago: int = 1,
        source: str = Event.Source.CLIENT,
        course: Course | None = None,
        restaurant: Restaurant | None = None,
        data: dict | None = None,
        valid_hash: bool = True,
        journey_id: str = "",
    ) -> Event:
        event = Event.objects.create(
            request_id=f"req_{uuid.uuid4()}",
            payload_hash="b" * 64 if source == Event.Source.CLIENT and valid_hash else "",
            event_type=event_type,
            profile=profile,
            anonymous_id=profile.anonymous_id,
            nickname=profile.nickname,
            session_id=f"session_{profile.pk}",
            journey_id=journey_id,
            occurred_at=self.now - timedelta(days=days_ago),
            source=source,
            course=course,
            restaurant=restaurant,
            data=data or {},
        )
        received_at = self.now - timedelta(days=days_ago)
        Event.objects.filter(pk=event.pk).update(received_at=received_at)
        event.received_at = received_at
        return event

    def test_kpi_rates_use_ui_events_and_server_visit_denominator(self):
        # Two real visitors; the forged client visit must not enter the denominator.
        self.event(
            Event.EventType.USER_VISITED,
            self.profile_one,
            days_ago=2,
            source=Event.Source.SERVER,
        )
        self.event(
            Event.EventType.USER_VISITED,
            self.profile_one,
            days_ago=1,
            source=Event.Source.SERVER,
        )
        self.event(
            Event.EventType.USER_VISITED,
            self.profile_two,
            days_ago=1,
            source=Event.Source.SERVER,
        )
        self.event(
            Event.EventType.USER_VISITED,
            self.profile_forged,
            source=Event.Source.CLIENT,
        )

        journeys = {
            self.profile_one.pk: "journey_profile_one",
            self.profile_two.pk: "journey_profile_two",
        }
        for profile in (self.profile_one, self.profile_two):
            self.event(Event.EventType.COURSE_VIEWED, profile, course=self.course)
            self.event(
                Event.EventType.COURSE_FLOW_STARTED,
                profile,
                days_ago=2,
                course=self.course,
                data={"courseId": self.course.pk, "mode": "gps"},
                journey_id=journeys[profile.pk],
            )
            self.event(
                "restaurant_impression",
                profile,
                restaurant=self.restaurant,
                course=self.course,
            )
        self.event(
            Event.EventType.COURSE_FLOW_COMPLETED,
            self.profile_one,
            days_ago=1,
            course=self.course,
            data={"courseId": self.course.pk, "mode": "gps"},
            journey_id=journeys[self.profile_one.pk],
        )
        self.event(
            Event.EventType.RESTAURANT_CLICKED,
            self.profile_one,
            restaurant=self.restaurant,
            course=self.course,
        )
        self.event(
            Event.EventType.DIRECTIONS_CLICKED,
            self.profile_one,
            restaurant=self.restaurant,
            course=self.course,
        )
        self.event(
            "page_viewed", self.profile_one, data={"page": "room"}
        )
        self.event(
            "analytics_delivery_report",
            self.profile_one,
            data={
                "generatedCount": 10,
                "acknowledgedCount": 8,
                "rejectedCount": 1,
                "droppedCount": 1,
                "queueDepth": 0,
            },
        )

        completed = Activity.objects.create(
            profile=self.profile_one,
            course=self.course,
            status=Activity.Status.COMPLETED,
            started_at=self.now - timedelta(days=1, hours=2),
            start_verified_at=self.now - timedelta(days=1, hours=1, minutes=50),
            photo_verified_at=self.now - timedelta(days=1, hours=1),
            finish_verified_at=self.now - timedelta(days=1, minutes=5),
            completed_at=self.now - timedelta(days=1),
        )
        stopped = Activity.objects.create(
            profile=self.profile_two,
            course=self.course,
            status=Activity.Status.STOPPED,
            started_at=self.now - timedelta(days=1),
            stopped_at=self.now - timedelta(hours=12),
        )
        Completion.objects.create(
            activity=completed,
            profile=self.profile_one,
            course=self.course,
            course_name=self.course.name,
            distance=self.course.distance,
            duration_ms=7_200_000,
            started_at=completed.started_at,
            completed_at=completed.completed_at,
        )

        for profile, result in (
            (self.profile_one, "success"),
            (self.profile_one, "success"),
            (self.profile_two, "failure"),
        ):
            self.event(
                Event.EventType.LOCATION_VERIFICATION_ATTEMPTED,
                profile,
                source=Event.Source.SERVER,
                course=self.course,
                data={"courseId": self.course.pk, "result": result},
            )

        context = build_dashboard_context(
            self.start_date, self.end_date, self.course
        )
        metrics = context["metrics"]

        self.assertEqual(metrics["course_detail_view_rate"], 100.0)
        self.assertEqual(metrics["course_start_rate"], 100.0)
        self.assertEqual(metrics["course_completion_rate"], 50.0)
        self.assertEqual(metrics["location_verification_success_rate"], 66.7)
        self.assertIsNone(metrics["gps_acquisition_success_rate"])
        self.assertEqual(metrics["restaurant_click_rate"], 50.0)
        self.assertEqual(metrics["directions_click_rate"], 100.0)
        self.assertEqual(metrics["room_visit_rate"], 50.0)
        self.assertEqual(metrics["repeat_visit_rate"], 50.0)
        self.assertEqual(metrics["average_course_uses"], 1.0)
        self.assertEqual(metrics["course_interruption_rate"], 50.0)
        self.assertEqual(metrics["data_collection_success_rate"], 80.0)
        self.assertEqual(metrics["data_storage_integrity_rate"], 100.0)

        self.assertEqual(len(context["course_stats"]), 1)
        course_row = context["course_stats"][0]
        self.assertEqual(course_row["starts"], 2)
        self.assertEqual(course_row["completed"], 1)
        self.assertEqual(course_row["interrupted"], 1)

    def test_browser_geolocation_is_separate_from_server_verification(self):
        self.event(
            Event.EventType.GEOLOCATION_RESULT,
            self.profile_one,
            course=self.course,
            data={
                "courseId": self.course.pk,
                "result": "success",
                "accuracyBucket": "25_to_50m",
            },
        )
        self.event(
            Event.EventType.GEOLOCATION_RESULT,
            self.profile_two,
            course=self.course,
            data={"courseId": self.course.pk, "result": "permission_denied"},
        )

        context = build_dashboard_context(
            self.start_date, self.end_date, self.course
        )

        self.assertEqual(context["metrics"]["gps_acquisition_success_rate"], 50.0)
        self.assertIsNone(
            context["metrics"]["location_verification_success_rate"]
        )
        self.assertEqual(context["server_location_attempt_count"], 0)

    def test_route_page_views_do_not_count_as_start_or_completion(self):
        self.event(
            Event.EventType.USER_VISITED,
            self.profile_one,
            source=Event.Source.SERVER,
        )
        self.event(
            Event.EventType.PAGE_VIEWED,
            self.profile_one,
            course=self.course,
            data={"page": "activity", "courseId": self.course.pk},
        )
        self.event(
            Event.EventType.PAGE_VIEWED,
            self.profile_one,
            course=self.course,
            data={"page": "completion", "courseId": self.course.pk},
        )

        context = build_dashboard_context(
            self.start_date, self.end_date, self.course
        )

        self.assertIsNone(context["metrics"]["course_start_rate"])
        self.assertIsNone(context["metrics"]["course_completion_rate"])
        self.assertEqual(context["course_stats"][0]["starts"], 0)
        self.assertEqual(context["course_stats"][0]["completed"], 0)

    def test_course_filter_excludes_other_course_activity(self):
        other = create_course("other-course", "다른 코스")
        self.event(
            Event.EventType.USER_VISITED,
            self.profile_one,
            source=Event.Source.SERVER,
        )
        self.event(
            Event.EventType.USER_VISITED,
            self.profile_two,
            source=Event.Source.SERVER,
        )
        self.event(
            Event.EventType.COURSE_FLOW_STARTED,
            self.profile_one,
            course=self.course,
            data={"courseId": self.course.pk, "mode": "gps"},
            journey_id="journey_first_course",
        )
        self.event(
            Event.EventType.COURSE_FLOW_STARTED,
            self.profile_two,
            course=other,
            data={"courseId": other.pk, "mode": "gps"},
            journey_id="journey_other_course",
        )
        Activity.objects.create(
            profile=self.profile_one,
            course=self.course,
            status=Activity.Status.STOPPED,
            started_at=self.now - timedelta(hours=3),
            stopped_at=self.now - timedelta(hours=2),
        )
        Activity.objects.create(
            profile=self.profile_two,
            course=other,
            status=Activity.Status.STOPPED,
            started_at=self.now - timedelta(hours=3),
            stopped_at=self.now - timedelta(hours=2),
        )

        context = build_dashboard_context(
            self.start_date, self.end_date, self.course
        )

        self.assertEqual(context["metrics"]["average_course_uses"], 0.5)
        self.assertEqual(context["course_stats"][0]["id"], self.course.pk)
        self.assertEqual(context["course_stats"][0]["starts"], 1)

    def test_delivery_rate_does_not_double_count_carried_queue_depth(self):
        self.event(
            "analytics_delivery_report",
            self.profile_one,
            data={
                "generatedCount": 6,
                "acknowledgedCount": 3,
                "rejectedCount": 1,
                "droppedCount": 0,
                "queueDepth": 2,
            },
        )
        self.event(
            "analytics_delivery_report",
            self.profile_one,
            data={
                "generatedCount": 2,
                "acknowledgedCount": 2,
                "rejectedCount": 0,
                "droppedCount": 0,
                "queueDepth": 0,
            },
        )

        context = build_dashboard_context(self.start_date, self.end_date)

        # The two queued events in the first report are the same two resolved by
        # the second report. Raw generatedCount would incorrectly use 8.
        self.assertEqual(context["delivery_generated"], 8)
        self.assertEqual(context["delivery_resolved"], 6)
        self.assertEqual(context["metrics"]["data_collection_success_rate"], 83.3)

    def test_withdrawn_profile_product_records_are_excluded(self):
        withdrawn = AnonymousProfile.objects.create(
            nickname="철회",
            analytics_consent_version=0,
            analytics_consent_granted_at=None,
        )
        activity = Activity.objects.create(
            profile=withdrawn,
            course=self.course,
            status=Activity.Status.STOPPED,
            started_at=self.now - timedelta(hours=3),
            stopped_at=self.now - timedelta(hours=2),
        )
        self.event(
            Event.EventType.LOCATION_VERIFICATION_ATTEMPTED,
            withdrawn,
            source=Event.Source.SERVER,
            course=self.course,
            data={"courseId": self.course.pk, "result": "success"},
        )
        self.event(
            Event.EventType.COURSE_FLOW_STARTED,
            withdrawn,
            course=self.course,
            data={"courseId": self.course.pk, "mode": "gps"},
            journey_id="journey_withdrawn",
        )

        context = build_dashboard_context(
            self.start_date, self.end_date, self.course
        )

        self.assertIsNone(context["metrics"]["average_course_uses"])
        self.assertIsNone(
            context["metrics"]["location_verification_success_rate"]
        )
        self.assertEqual(context["course_stats"][0]["starts"], 0)
        self.assertEqual(context["course_stats"][0]["interrupted"], 0)

    def test_reconsent_does_not_retroactively_include_previous_epoch_records(self):
        latest_consent = self.now - timedelta(hours=1)
        profile = AnonymousProfile.objects.create(
            nickname="재동의",
            analytics_consent_version=1,
            analytics_consent_granted_at=latest_consent,
        )
        pre_consent_activity = Activity.objects.create(
            profile=profile,
            course=self.course,
            status=Activity.Status.COMPLETED,
            started_at=self.now - timedelta(hours=4),
            start_verified_at=self.now - timedelta(hours=3, minutes=50),
            photo_verified_at=self.now - timedelta(hours=3),
            finish_verified_at=self.now - timedelta(hours=2, minutes=10),
            completed_at=self.now - timedelta(hours=2),
        )
        Completion.objects.create(
            activity=pre_consent_activity,
            profile=profile,
            course=self.course,
            course_name=self.course.name,
            distance=self.course.distance,
            duration_ms=7_200_000,
            started_at=pre_consent_activity.started_at,
            completed_at=pre_consent_activity.completed_at,
        )
        self.event(
            Event.EventType.LOCATION_VERIFICATION_ATTEMPTED,
            profile,
            days_ago=1,
            source=Event.Source.SERVER,
            course=self.course,
            data={"courseId": self.course.pk, "result": "success"},
        )
        self.event(
            Event.EventType.COURSE_FLOW_STARTED,
            profile,
            days_ago=1,
            course=self.course,
            data={"courseId": self.course.pk, "mode": "gps"},
            journey_id="journey_before_reconsent",
        )

        context = build_dashboard_context(
            self.start_date, self.end_date, self.course
        )

        self.assertIsNone(context["metrics"]["average_course_uses"])
        self.assertIsNone(
            context["metrics"]["location_verification_success_rate"]
        )
        self.assertEqual(sum(row["completions"] for row in context["trend"]), 0)
        self.assertEqual(context["course_stats"][0]["starts"], 0)
        self.assertEqual(context["course_stats"][0]["completed"], 0)
