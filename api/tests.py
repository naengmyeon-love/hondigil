import uuid
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.throttling import ScopedRateThrottle

from .models import Activity, AnonymousProfile, Completion, Course, Event, Restaurant


class ModelAndSeedTests(TestCase):
    def seed_demo(self):
        call_command("seed_demo", stdout=StringIO())

    def test_seed_demo_is_idempotent(self):
        self.seed_demo()
        self.assertEqual(Course.objects.count(), 6)
        self.assertEqual(Restaurant.objects.count(), 8)

        self.seed_demo()
        self.assertEqual(Course.objects.count(), 6)
        self.assertEqual(Restaurant.objects.count(), 8)
        self.assertSetEqual(
            set(Restaurant.objects.get(pk="saryeoni-bapsang").courses.values_list("pk", flat=True)),
            {"saryeoni", "bijarim"},
        )

    def test_anonymous_profile_exposes_prefixed_anonymous_id(self):
        profile = AnonymousProfile.objects.create(nickname="혼디러")

        self.assertEqual(profile.anonymous_id, f"anon_{profile.id}")

    def test_profile_can_have_only_one_active_activity(self):
        self.seed_demo()
        profile = AnonymousProfile.objects.create(nickname="걷는사람")
        course = Course.objects.get(pk="saryeoni")
        Activity.objects.create(profile=profile, course=course)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Activity.objects.create(profile=profile, course=course)

    def test_completed_activity_requires_all_verifications(self):
        self.seed_demo()
        profile = AnonymousProfile.objects.create(nickname="완주자")
        course = Course.objects.get(pk="aewol-handam")
        completed_at = timezone.now()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Activity.objects.create(
                    profile=profile,
                    course=course,
                    status=Activity.Status.COMPLETED,
                    completed_at=completed_at,
                )

        valid = Activity.objects.create(
            profile=profile,
            course=course,
            status=Activity.Status.COMPLETED,
            start_verified_at=completed_at,
            photo_verified_at=completed_at,
            finish_verified_at=completed_at,
            completed_at=completed_at,
        )
        self.assertEqual(valid.status, Activity.Status.COMPLETED)

    def test_course_full_clean_validates_route_coordinates_and_supplies(self):
        self.seed_demo()
        course = Course.objects.get(pk="saryeoni")
        course.full_clean()

        invalid_values = (
            ("route", [[33.4086, 126.6414]]),
            ("start_lat", 91),
            ("supplies", [""]),
        )
        for field_name, value in invalid_values:
            with self.subTest(field=field_name):
                course.refresh_from_db()
                setattr(course, field_name, value)
                with self.assertRaises(ValidationError) as raised:
                    course.full_clean()
                self.assertIn(field_name, raised.exception.message_dict)


class APIIntegrationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=StringIO())

    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)
        self.analytics_epoch = str(uuid.uuid4())
        response = self.client.get("/api/v1/bootstrap/")
        self.assertEqual(response.status_code, 200)
        self.csrf = self.client.cookies["csrftoken"].value

    def post(self, path, data=None, *, client=None, csrf=None):
        active_client = client or self.client
        token = self.csrf if csrf is None else csrf
        headers = {"HTTP_X_CSRFTOKEN": token} if token else {}
        return active_client.post(path, data or {}, format="json", **headers)

    def register(self, nickname="혼디러", *, client=None, csrf=None):
        return self.post(
            "/api/v1/session/anonymous/",
            {"nickname": nickname},
            client=client,
            csrf=csrf,
        )

    def grant_analytics(self):
        response = self.post("/api/v1/analytics/session/", {})
        if response.status_code in (200, 201):
            self.analytics_epoch = response.json()["consentEpoch"]
        return response

    def start_activity(self, course_id="saryeoni"):
        response = self.post("/api/v1/activities/", {"courseId": course_id})
        self.assertEqual(response.status_code, 201)
        return response.json()["activity"]

    def test_bootstrap_seeds_data_and_session_requires_csrf(self):
        bootstrap = self.client.get("/api/v1/bootstrap/")
        payload = bootstrap.json()

        self.assertEqual(len(payload["courses"]), 6)
        self.assertEqual(len(payload["restaurants"]), 8)
        self.assertFalse(payload["authenticated"])
        rejected = self.client.post(
            "/api/v1/session/anonymous/",
            {"nickname": "무토큰"},
            format="json",
        )
        self.assertEqual(rejected.status_code, 403)
        self.assertEqual(rejected.json()["code"], "CSRF_FAILED")

    def test_bootstrap_get_does_not_update_last_seen(self):
        self.assertEqual(self.register().status_code, 201)
        profile = AnonymousProfile.objects.get(pk=self.client.session["anonymous_profile_id"])
        last_seen_at = profile.last_seen_at

        self.assertEqual(self.client.get("/api/v1/bootstrap/").status_code, 200)

        profile.refresh_from_db()
        self.assertEqual(profile.last_seen_at, last_seen_at)

    def test_active_activity_conflict_and_owner_isolation(self):
        self.assertEqual(self.register().status_code, 201)
        activity = self.start_activity()

        conflict = self.post("/api/v1/activities/", {"courseId": "bijarim"})
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.json()["code"], "ACTIVE_ACTIVITY_EXISTS")

        other = APIClient(enforce_csrf_checks=True)
        other.get("/api/v1/bootstrap/")
        other_csrf = other.cookies["csrftoken"].value
        self.assertEqual(self.register("다른사용자", client=other, csrf=other_csrf).status_code, 201)
        hidden = other.get(f"/api/v1/activities/{activity['id']}/")
        self.assertEqual(hidden.status_code, 404)

    def test_server_enforces_verification_order_and_idempotent_completion(self):
        self.register()
        activity = self.start_activity()
        activity_id = activity["id"]
        course = Course.objects.get(pk=activity["courseId"])

        premature_finish = self.post(
            f"/api/v1/activities/{activity_id}/verify-location/",
            {
                "target": "finish",
                "latitude": course.end_lat,
                "longitude": course.end_lng,
                "accuracyM": 5,
            },
        )
        self.assertEqual(premature_finish.status_code, 409)
        self.assertEqual(premature_finish.json()["code"], "VERIFICATION_ORDER_INVALID")

        start = self.post(
            f"/api/v1/activities/{activity_id}/verify-location/",
            {
                "target": "start",
                "latitude": course.start_lat,
                "longitude": course.start_lng,
                "accuracyM": 5,
                "distanceM": 999999,
                "result": "failure",
            },
        )
        self.assertEqual(start.status_code, 200)
        self.assertTrue(start.json()["verified"])
        self.assertLessEqual(start.json()["distanceM"], 1)

        raw_photo = self.post(
            f"/api/v1/activities/{activity_id}/verify-photo/",
            {"fileType": "image/png", "fileSize": 1024, "photoBase64": "not-stored"},
        )
        self.assertEqual(raw_photo.status_code, 400)
        self.assertEqual(raw_photo.json()["code"], "PHOTO_CONTENT_REJECTED")

        photo = self.post(
            f"/api/v1/activities/{activity_id}/verify-photo/",
            {"fileType": "image/png", "fileSize": 1024, "fileName": "private-name.png"},
        )
        self.assertEqual(photo.status_code, 200)
        self.assertTrue(photo.json()["verified"])

        finish = self.post(
            f"/api/v1/activities/{activity_id}/verify-location/",
            {
                "target": "finish",
                "latitude": course.end_lat,
                "longitude": course.end_lng,
                "accuracyM": 5,
            },
        )
        self.assertEqual(finish.status_code, 200)
        self.assertTrue(finish.json()["verified"])

        completed = self.post(f"/api/v1/activities/{activity_id}/complete/")
        repeated = self.post(f"/api/v1/activities/{activity_id}/complete/")
        self.assertEqual(completed.status_code, 201)
        self.assertEqual(repeated.status_code, 200)
        self.assertTrue(repeated.json()["duplicate"])
        self.assertEqual(Completion.objects.filter(activity_id=activity_id).count(), 1)
        saved_activity = Activity.objects.get(pk=activity_id)
        self.assertEqual(saved_activity.photo_content_type, "image/png")
        self.assertFalse(hasattr(saved_activity, "photo_name"))

    def test_event_requires_csrf_profile_and_matching_owner(self):
        payload = {
            "schemaVersion": 1,
            "requestId": f"req_{uuid.uuid4()}",
            "eventType": "page_viewed",
            "consentEpoch": self.analytics_epoch,
            "occurredAt": timezone.now().isoformat(),
            "data": {"page": "home"},
        }
        without_csrf = self.client.post("/api/v1/events/", payload, format="json")
        self.assertEqual(without_csrf.status_code, 403)
        self.assertEqual(without_csrf.json()["code"], "CSRF_FAILED")

        wrong_origin = self.client.post(
            "/api/v1/events/",
            payload,
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf,
            HTTP_ORIGIN="https://attacker.example",
        )
        self.assertEqual(wrong_origin.status_code, 403)
        self.assertEqual(wrong_origin.json()["code"], "CSRF_FAILED")

        without_profile = self.post("/api/v1/events/", payload)
        self.assertEqual(without_profile.status_code, 401)
        self.assertEqual(without_profile.json()["code"], "ANALYTICS_PROFILE_REQUIRED")

        self.assertEqual(self.register().status_code, 201)
        self.assertIn(self.grant_analytics().status_code, (200, 201))
        payload["consentEpoch"] = self.analytics_epoch
        text_plain = self.client.generic(
            "POST",
            "/api/v1/events/",
            data="{}",
            content_type="text/plain;charset=utf-8",
            HTTP_X_CSRFTOKEN=self.csrf,
        )
        self.assertEqual(text_plain.status_code, 415)

        payload["anonymousId"] = f"anon_{uuid.uuid4()}"
        wrong_owner = self.post("/api/v1/events/", payload)
        self.assertEqual(wrong_owner.status_code, 403)
        self.assertEqual(wrong_owner.json()["code"], "FORBIDDEN")

        oversized = dict(payload)
        oversized["requestId"] = f"req_{uuid.uuid4()}"
        oversized["anonymousId"] = AnonymousProfile.objects.get(
            pk=self.client.session["analytics_profile_id"]
        ).anonymous_id
        oversized["data"] = {"page": "home", "padding": "x" * (65 * 1024)}
        too_large = self.post("/api/v1/events/", oversized)
        self.assertEqual(too_large.status_code, 413)
        self.assertEqual(too_large.json()["code"], "PAYLOAD_TOO_LARGE")

    def test_json_event_is_idempotent_and_rejects_conflicts_and_sensitive_data(self):
        self.assertEqual(self.register("방문자").status_code, 201)
        self.assertIn(self.grant_analytics().status_code, (200, 201))
        profile = AnonymousProfile.objects.get(pk=self.client.session["analytics_profile_id"])
        request_id = f"req_{uuid.uuid4()}"
        payload = {
            "schemaVersion": 1,
            "requestId": request_id,
            "eventType": "page_viewed",
            "consentEpoch": self.analytics_epoch,
            "anonymousId": profile.anonymous_id,
            "nickname": "방문자",
            "occurredAt": timezone.now().isoformat(),
            "data": {"page": "home"},
        }

        def send(value):
            return self.post("/api/v1/events/", value)

        first = send(payload)
        duplicate = send(payload)
        self.assertEqual(first.status_code, 200)
        self.assertFalse(first.json()["duplicate"])
        self.assertTrue(duplicate.json()["duplicate"])
        self.assertEqual(Event.objects.filter(request_id=request_id).count(), 1)
        self.assertEqual(Event.objects.get(request_id=request_id).nickname, "")

        changed = dict(payload)
        changed["data"] = {"page": "history"}
        conflict = send(changed)
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.json()["code"], "REQUEST_ID_CONFLICT")

        sensitive = dict(payload)
        sensitive["requestId"] = f"req_{uuid.uuid4()}"
        sensitive["data"] = {"token": "must-not-be-stored"}
        rejected = send(sensitive)
        self.assertEqual(rejected.status_code, 400)
        self.assertEqual(rejected.json()["code"], "VALIDATION_ERROR")

    def test_course_filters(self):
        response = self.client.get(
            "/api/v1/courses/",
            {"type": "walk", "distanceMin": "4", "distanceMax": "7", "difficulty": "쉬움"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {course["id"] for course in response.json()["courses"]},
            {"saryeoni", "aewol-handam"},
        )

    def test_completion_reset_preserves_active_and_stopped_activities(self):
        self.register()
        profile = AnonymousProfile.objects.get(pk=self.client.session["anonymous_profile_id"])
        now = timezone.now()
        active = Activity.objects.create(profile=profile, course=Course.objects.get(pk="saryeoni"))
        stopped = Activity.objects.create(
            profile=profile,
            course=Course.objects.get(pk="bijarim"),
            status=Activity.Status.STOPPED,
            stopped_at=now,
        )
        completed = Activity.objects.create(
            profile=profile,
            course=Course.objects.get(pk="aewol-handam"),
            status=Activity.Status.COMPLETED,
            start_verified_at=now,
            photo_verified_at=now,
            finish_verified_at=now,
            completed_at=now,
        )
        completion_end = completed.started_at + timedelta(minutes=1)
        completed.completed_at = completion_end
        completed.save(update_fields=("completed_at", "updated_at"))
        Completion.objects.create(
            activity=completed,
            profile=profile,
            course=completed.course,
            course_name=completed.course.name,
            distance=completed.course.distance,
            duration_ms=60_000,
            started_at=completed.started_at,
            completed_at=completion_end,
        )

        response = self.client.delete(
            "/api/v1/completions/",
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["deletedCount"], 1)
        self.assertFalse(Activity.objects.filter(pk=completed.pk).exists())
        self.assertTrue(Activity.objects.filter(pk=active.pk).exists())
        self.assertTrue(Activity.objects.filter(pk=stopped.pk).exists())

    def test_me_data_reset_preserves_profile_nickname_and_session(self):
        self.register("기록지우기")
        self.assertIn(self.grant_analytics().status_code, (200, 201))
        profile_id = self.client.session["anonymous_profile_id"]
        profile = AnonymousProfile.objects.get(pk=profile_id)
        analytics_profile = AnonymousProfile.objects.get(
            pk=self.client.session["analytics_profile_id"]
        )
        Activity.objects.create(profile=profile, course=Course.objects.get(pk="saryeoni"))
        self.assertGreater(Event.objects.filter(profile=analytics_profile).count(), 0)

        response = self.client.delete(
            "/api/v1/me/data/",
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf,
        )

        self.assertEqual(response.status_code, 204)
        profile.refresh_from_db()
        self.assertEqual(profile.nickname, "기록지우기")
        self.assertEqual(str(self.client.session["anonymous_profile_id"]), str(profile.id))
        self.assertFalse(Activity.objects.filter(profile=profile).exists())
        self.assertFalse(Event.objects.filter(profile=profile).exists())
        self.assertTrue(Event.objects.filter(profile=analytics_profile).exists())
        self.assertEqual(self.client.get("/api/v1/me/").status_code, 200)

    def test_full_profile_erasure_deletes_separate_analytics_subject(self):
        self.assertEqual(self.register("완전삭제").status_code, 201)
        self.assertIn(self.grant_analytics().status_code, (200, 201))
        product_id = self.client.session["anonymous_profile_id"]
        analytics_id = self.client.session["analytics_profile_id"]
        analytics_profile = AnonymousProfile.objects.get(pk=analytics_id)
        self.assertTrue(Event.objects.filter(profile=analytics_profile).exists())

        response = self.client.delete(
            "/api/v1/me/",
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf,
        )

        self.assertEqual(response.status_code, 204)
        self.assertFalse(AnonymousProfile.objects.filter(pk=product_id).exists())
        self.assertFalse(AnonymousProfile.objects.filter(pk=analytics_id).exists())
        self.assertFalse(Event.objects.filter(
            Q(profile_id=analytics_id) | Q(anonymous_id=analytics_profile.anonymous_id)
        ).exists())

    def test_event_ingest_is_rate_limited(self):
        cache.clear()
        self.assertEqual(self.register("속도제한").status_code, 201)
        self.assertIn(self.grant_analytics().status_code, (200, 201))
        profile = AnonymousProfile.objects.get(pk=self.client.session["analytics_profile_id"])
        cache.clear()
        statuses = []
        with patch.dict(ScopedRateThrottle.THROTTLE_RATES, {"event_ingest": "2/minute"}):
            for _index in range(3):
                payload = {
                    "schemaVersion": 1,
                    "requestId": f"req_{uuid.uuid4()}",
                    "eventType": "page_viewed",
                    "consentEpoch": self.analytics_epoch,
                    "anonymousId": profile.anonymous_id,
                    "nickname": profile.nickname,
                    "occurredAt": timezone.now().isoformat(),
                    "data": {"page": "home"},
                }
                response = self.post("/api/v1/events/", payload)
                statuses.append(response.status_code)
        cache.clear()

        self.assertEqual(statuses, [200, 200, 429])
