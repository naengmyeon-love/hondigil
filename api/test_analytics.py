import importlib
import uuid
from datetime import timedelta
from io import StringIO

from django.conf import settings
from django.apps import apps as django_apps
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from .models import Activity, AnonymousProfile, Completion, Course, Event, VerificationAttempt
from .services import maybe_purge_expired_analytics


class AnalyticsIngestionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=StringIO())

    def setUp(self):
        cache.clear()
        self.consent_epoch = str(uuid.uuid4())
        self.client = APIClient(enforce_csrf_checks=True)
        response = self.client.get("/api/v1/bootstrap/")
        self.assertEqual(response.status_code, 200)
        self.csrf = self.client.cookies[settings.CSRF_COOKIE_NAME].value

    def post(self, path, data=None, **extra):
        return self.client.post(
            path,
            {} if data is None else data,
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf,
            **extra,
        )

    def open_analytics_session(self):
        response = self.post("/api/v1/analytics/session/", {})
        self.assertIn(response.status_code, (200, 201))
        self.consent_epoch = response.json()["consentEpoch"]
        return response

    def attach_product_profile(self) -> AnonymousProfile:
        profile = AnonymousProfile.objects.create(nickname="제품테스트")
        session = self.client.session
        session["anonymous_profile_id"] = str(profile.pk)
        session.save()
        return profile

    def event_payload(self, event_type="page_viewed", data=None, **overrides):
        payload = {
            "schemaVersion": 1,
            "requestId": f"evt_{uuid.uuid4()}",
            "eventType": event_type,
            "consentEpoch": self.consent_epoch,
            "sessionId": f"ses_{uuid.uuid4()}",
            "appVersion": "2026.07.21",
            "occurredAt": timezone.now().isoformat(),
            "data": data or {"page": "home"},
        }
        payload.update(overrides)
        return payload

    def test_analytics_session_is_csrf_protected_and_never_accepts_identity(self):
        no_csrf = self.client.post("/api/v1/analytics/session/", {}, format="json")
        self.assertEqual(no_csrf.status_code, 403)

        multipart = self.client.post(
            "/api/v1/session/",
            {"nickname": "멀티파트"},
            HTTP_X_CSRFTOKEN=self.csrf,
        )
        self.assertEqual(multipart.status_code, 415)

        rejected = self.post("/api/v1/analytics/session/", {"nickname": "보내지 않음"})
        self.assertEqual(rejected.status_code, 400)

        response = self.open_analytics_session()
        self.assertEqual(response.status_code, 201)
        self.assertNotIn("nickname", response.json())
        self.assertNotIn("anonymousId", response.json())
        profile = AnonymousProfile.objects.get(pk=self.client.session["analytics_profile_id"])
        self.assertEqual(profile.nickname, "")
        self.assertEqual(profile.analytics_consent_version, 1)
        self.assertIsNotNone(profile.analytics_consent_granted_at)
        self.assertEqual(str(profile.analytics_consent_epoch), self.consent_epoch)
        self.assertTrue(Event.objects.filter(
            profile=profile,
            event_type=Event.EventType.USER_VISITED,
            source=Event.Source.SERVER,
        ).exists())

    def test_client_event_uses_server_profile_and_stable_idempotency_hash(self):
        self.open_analytics_session()
        profile = AnonymousProfile.objects.get(pk=self.client.session["analytics_profile_id"])
        product_profile = self.attach_product_profile()
        payload = self.event_payload(
            anonymousId=profile.anonymous_id,
            nickname="클라이언트 닉네임은 저장 금지",
        )

        first = self.post("/api/v1/events/", payload)
        self.assertEqual(first.status_code, 200)
        event = Event.objects.get(request_id=payload["requestId"])
        self.assertEqual(event.profile, profile)
        self.assertEqual(event.nickname, "")
        self.assertEqual(event.session_id, payload["sessionId"])
        self.assertEqual(event.app_version, payload["appVersion"])

        product_profile.nickname = "변경된 제품 닉네임"
        product_profile.save(update_fields=("nickname", "updated_at"))
        duplicate = self.post("/api/v1/events/", payload)
        self.assertEqual(duplicate.status_code, 200)
        self.assertTrue(duplicate.json()["duplicate"])
        self.assertEqual(Event.objects.filter(request_id=payload["requestId"]).count(), 1)

        expired_epoch = self.event_payload(consentEpoch=str(uuid.uuid4()))
        expired = self.post("/api/v1/events/", expired_epoch)
        self.assertEqual(expired.status_code, 409)
        self.assertEqual(expired.json()["code"], "CONSENT_EPOCH_EXPIRED")

    def test_server_authority_events_and_precise_location_keys_are_rejected(self):
        self.open_analytics_session()
        forged = self.event_payload(
            event_type="course_completed",
            data={"courseId": "saryeoni", "result": "success"},
        )
        response = self.post("/api/v1/events/", forged)
        self.assertEqual(response.status_code, 400)

        raw_location = self.event_payload(data={"page": "home", "latitude": 33.4})
        response = self.post("/api/v1/events/", raw_location)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Event.objects.filter(request_id=raw_location["requestId"]).exists())

    def test_activity_id_must_belong_to_the_session_profile(self):
        self.open_analytics_session()
        other_profile = AnonymousProfile.objects.create()
        other_activity = Activity.objects.create(
            profile=other_profile,
            course=Course.objects.get(pk="saryeoni"),
        )
        payload = self.event_payload(
            event_type="course_viewed",
            data={"courseId": "saryeoni"},
            activityId=str(other_activity.id),
        )

        response = self.post("/api/v1/events/", payload)

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "ACTIVITY_NOT_FOUND")

    def test_client_journey_and_geolocation_events_are_strictly_bounded(self):
        self.open_analytics_session()
        journey_id = f"jny_{uuid.uuid4()}"
        started = self.event_payload(
            event_type=Event.EventType.COURSE_FLOW_STARTED,
            journeyId=journey_id,
            data={"courseId": "saryeoni", "mode": "gps"},
        )
        location = self.event_payload(
            event_type=Event.EventType.GEOLOCATION_RESULT,
            data={
                "courseId": "saryeoni",
                "result": "success",
                "accuracyBucket": "25_to_50m",
            },
        )

        self.assertEqual(self.post("/api/v1/events/", started).status_code, 200)
        self.assertEqual(self.post("/api/v1/events/", location).status_code, 200)
        saved = Event.objects.get(request_id=started["requestId"])
        self.assertEqual(saved.journey_id, journey_id)
        self.assertEqual(saved.activity_id, "")

        missing_journey = self.event_payload(
            event_type=Event.EventType.COURSE_FLOW_COMPLETED,
            data={"courseId": "saryeoni", "mode": "gps"},
        )
        journey_on_page = self.event_payload(journeyId=journey_id)
        precise_location = self.event_payload(
            event_type=Event.EventType.GEOLOCATION_RESULT,
            data={
                "courseId": "saryeoni",
                "result": "success",
                "accuracyBucket": "under_25m",
                "latitude": 33.4,
            },
        )

        for rejected in (missing_journey, journey_on_page, precise_location):
            self.assertEqual(self.post("/api/v1/events/", rejected).status_code, 400)
            self.assertFalse(
                Event.objects.filter(request_id=rejected["requestId"]).exists()
            )

    def test_restaurant_event_rejects_mismatched_course_context(self):
        self.open_analytics_session()
        mismatch = self.event_payload(
            event_type="restaurant_impression",
            data={"restaurantId": "saryeoni-bapsang", "courseId": "aewol-handam"},
        )
        matched = self.event_payload(
            event_type="restaurant_impression",
            data={"restaurantId": "saryeoni-bapsang", "courseId": "saryeoni"},
        )

        rejected = self.post("/api/v1/events/", mismatch)
        accepted = self.post("/api/v1/events/", matched)

        self.assertEqual(rejected.status_code, 400)
        self.assertEqual(rejected.json()["code"], "RESTAURANT_COURSE_MISMATCH")
        self.assertEqual(accepted.status_code, 200)

    def test_batch_returns_per_item_acknowledgements_without_identity(self):
        self.open_analytics_session()
        accepted = self.event_payload()
        duplicate = dict(accepted)
        rejected = self.event_payload(data={"page": "home", "unexpected": "no"})

        response = self.post(
            "/api/v1/events/batch/",
            {"events": [accepted, duplicate, rejected]},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["acceptedCount"], 1)
        self.assertEqual(body["duplicateCount"], 1)
        self.assertEqual(body["rejectedCount"], 1)
        self.assertEqual(
            [item["status"] for item in body["results"]],
            ["accepted", "duplicate", "rejected"],
        )
        self.assertNotIn("anonymousId", body)
        self.assertNotIn("nickname", body)

    def test_batch_size_and_delivery_report_shape_are_bounded(self):
        self.open_analytics_session()
        too_many = [self.event_payload() for _index in range(21)]
        response = self.post("/api/v1/events/batch/", {"events": too_many})
        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.json()["code"], "BATCH_TOO_LARGE")

        valid_report = self.event_payload(
            event_type="analytics_delivery_report",
            data={
                "generatedCount": 6,
                "acknowledgedCount": 3,
                "rejectedCount": 1,
                "droppedCount": 0,
                "queueDepth": 2,
            },
        )
        self.assertEqual(self.post("/api/v1/events/", valid_report).status_code, 200)

        invalid_report = self.event_payload(
            event_type="analytics_delivery_report",
            data={
                "generatedCount": True,
                "acknowledgedCount": 3,
                "rejectedCount": 1,
                "droppedCount": 0,
                "queueDepth": 2,
            },
        )
        self.assertEqual(self.post("/api/v1/events/", invalid_report).status_code, 400)

    def test_occurred_at_is_bounded(self):
        self.open_analytics_session()
        stale = self.event_payload(
            occurredAt=(timezone.now() - timedelta(days=31)).isoformat(),
        )
        future = self.event_payload(
            occurredAt=(timezone.now() + timedelta(minutes=11)).isoformat(),
        )

        self.assertEqual(self.post("/api/v1/events/", stale).status_code, 400)
        self.assertEqual(self.post("/api/v1/events/", future).status_code, 400)

    @override_settings(API_WRITE_THROTTLE_RATE="2/minute")
    def test_state_changing_api_is_rate_limited_per_profile_and_ip(self):
        self.open_analytics_session()
        self.attach_product_profile()
        first = self.post("/api/v1/activities/", {"courseId": "saryeoni"})
        conflict = self.post("/api/v1/activities/", {"courseId": "bijarim"})
        throttled = self.post("/api/v1/activities/", {"courseId": "aewol-handam"})

        self.assertEqual(first.status_code, 201)
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(throttled.status_code, 429)

    def test_consent_withdrawal_deletes_only_analytics(self):
        self.open_analytics_session()
        profile = AnonymousProfile.objects.get(pk=self.client.session["analytics_profile_id"])
        course = Course.objects.get(pk="saryeoni")
        now = timezone.now()
        activity = Activity.objects.create(
            profile=profile,
            course=course,
            status=Activity.Status.COMPLETED,
            start_verified_at=now,
            photo_verified_at=now,
            finish_verified_at=now,
            completed_at=now,
        )
        completed_at = activity.started_at + timedelta(seconds=1)
        activity.completed_at = completed_at
        activity.save(update_fields=("completed_at", "updated_at"))
        completion = Completion.objects.create(
            activity=activity,
            profile=profile,
            course=course,
            course_name=course.name,
            distance=course.distance,
            duration_ms=1_000,
            started_at=activity.started_at,
            completed_at=completed_at,
        )
        self.assertGreater(Event.objects.filter(profile=profile).count(), 0)
        previous_consent_epoch = profile.analytics_consent_granted_at

        delete_only = self.client.delete(
            "/api/v1/me/analytics/",
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf,
        )
        self.assertEqual(delete_only.status_code, 200)
        self.assertFalse(delete_only.json()["withdrawn"])
        self.consent_epoch = delete_only.json()["consentEpoch"]
        profile.refresh_from_db()
        self.assertEqual(profile.analytics_consent_version, 1)
        self.assertIsNotNone(profile.analytics_consent_granted_at)
        self.assertGreater(profile.analytics_consent_granted_at, previous_consent_epoch)
        self.assertLess(activity.started_at, profile.analytics_consent_granted_at)
        self.assertEqual(
            Event.objects.filter(
                profile=profile,
                event_type=Event.EventType.USER_VISITED,
                source=Event.Source.SERVER,
            ).count(),
            1,
        )
        self.assertEqual(self.post("/api/v1/events/", self.event_payload()).status_code, 200)

        response = self.client.delete(
            "/api/v1/me/analytics/?withdraw=1",
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf,
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["withdrawn"])
        profile.refresh_from_db()
        self.assertEqual(profile.analytics_consent_version, 0)
        self.assertIsNone(profile.analytics_consent_granted_at)
        self.assertFalse(Event.objects.filter(profile=profile).exists())
        self.assertTrue(Activity.objects.filter(pk=activity.pk).exists())
        self.assertTrue(Completion.objects.filter(pk=completion.pk).exists())
        rejected = self.post("/api/v1/events/", self.event_payload())
        self.assertEqual(rejected.status_code, 403)
        self.assertEqual(rejected.json()["code"], "ANALYTICS_CONSENT_REQUIRED")

    def test_location_verification_discards_coordinates_and_detects_conflicts(self):
        self.open_analytics_session()
        self.attach_product_profile()
        start = self.post("/api/v1/activities/", {"courseId": "saryeoni"})
        self.assertEqual(start.status_code, 201)
        activity_id = start.json()["activity"]["id"]
        course = Course.objects.get(pk="saryeoni")
        request_id = f"gps_{uuid.uuid4()}"
        payload = {
            "requestId": request_id,
            "target": "start",
            "latitude": course.start_lat,
            "longitude": course.start_lng,
            "accuracyM": 7.25,
        }

        first = self.post(f"/api/v1/activities/{activity_id}/verify-location/", payload)
        duplicate = self.post(f"/api/v1/activities/{activity_id}/verify-location/", payload)
        changed = dict(payload, latitude=0.0, longitude=0.0)
        conflict = self.post(f"/api/v1/activities/{activity_id}/verify-location/", changed)

        self.assertEqual(first.status_code, 200)
        self.assertTrue(first.json()["verified"])
        self.assertTrue(duplicate.json()["duplicate"])
        self.assertEqual(conflict.status_code, 409)
        attempt = VerificationAttempt.objects.get(request_id=request_id)
        for field in (
            "lat", "lng", "target_lat", "target_lng", "accuracy_m",
            "distance_m", "effective_radius_m",
        ):
            self.assertIsNone(getattr(attempt, field))
        event = Event.objects.get(
            event_type=Event.EventType.LOCATION_VERIFICATION_ATTEMPTED,
            course_id="saryeoni",
        )
        self.assertEqual(event.source, Event.Source.SERVER)
        self.assertEqual(event.activity_id, "")
        self.assertEqual(str(event.profile_id), self.client.session["analytics_profile_id"])
        self.assertSetEqual(set(event.data), {
            "courseId", "target", "result", "reason", "accuracyBucket",
        })

    def test_location_verification_rejects_non_finite_values_without_writes(self):
        self.open_analytics_session()
        self.attach_product_profile()
        start = self.post("/api/v1/activities/", {"courseId": "saryeoni"})
        activity_id = start.json()["activity"]["id"]
        course = Course.objects.get(pk="saryeoni")
        base = {
            "target": "start",
            "latitude": course.start_lat,
            "longitude": course.start_lng,
            "accuracyM": 8,
        }
        for field, value in (
            ("latitude", "NaN"),
            ("longitude", "Infinity"),
            ("accuracyM", "NaN"),
        ):
            with self.subTest(field=field):
                payload = dict(base, requestId=f"gps_{uuid.uuid4()}")
                payload[field] = value
                response = self.post(
                    f"/api/v1/activities/{activity_id}/verify-location/",
                    payload,
                )
                self.assertEqual(response.status_code, 400)

        with override_settings(GPS_RADIUS_METERS=float("nan")):
            unavailable = self.post(
                f"/api/v1/activities/{activity_id}/verify-location/",
                dict(base, requestId=f"gps_{uuid.uuid4()}"),
            )
        self.assertEqual(unavailable.status_code, 503)
        self.assertFalse(VerificationAttempt.objects.filter(activity_id=activity_id).exists())
        self.assertFalse(Event.objects.filter(
            activity_id=activity_id,
            event_type=Event.EventType.LOCATION_VERIFICATION_ATTEMPTED,
        ).exists())

    @override_settings(ANALYTICS_RETENTION_DAYS=30)
    def test_daily_retention_purges_events_and_verification_attempts_once(self):
        profile = AnonymousProfile.objects.create()
        course = Course.objects.get(pk="saryeoni")
        activity = Activity.objects.create(profile=profile, course=course)
        old_event = Event.objects.create(
            request_id=f"srv_{uuid.uuid4()}",
            event_type=Event.EventType.USER_VISITED,
            profile=profile,
            occurred_at=timezone.now() - timedelta(days=40),
            source=Event.Source.SERVER,
        )
        old_attempt = VerificationAttempt.objects.create(
            activity=activity,
            request_id=f"gps_{uuid.uuid4()}",
            kind=VerificationAttempt.Kind.START_LOCATION,
            result=VerificationAttempt.Result.FAILURE,
        )
        old_time = timezone.now() - timedelta(days=40)
        Event.objects.filter(pk=old_event.pk).update(received_at=old_time)
        VerificationAttempt.objects.filter(pk=old_attempt.pk).update(created_at=old_time)

        deleted = maybe_purge_expired_analytics()

        self.assertEqual(deleted, 2)
        self.assertEqual(maybe_purge_expired_analytics(), 0)
        self.assertFalse(Event.objects.filter(pk=old_event.pk).exists())
        self.assertFalse(VerificationAttempt.objects.filter(pk=old_attempt.pk).exists())

    def test_migration_removes_all_pre_consent_legacy_analytics(self):
        profile = AnonymousProfile.objects.create()
        now = timezone.now()
        unsafe = Event.objects.create(
            request_id=f"srv_{uuid.uuid4()}",
            event_type=Event.EventType.START_VERIFIED,
            profile=profile,
            occurred_at=now,
            data={"latitude": 33.4086, "longitude": 126.6414, "accuracyM": 4},
            source=Event.Source.SERVER,
        )
        safe = Event.objects.create(
            request_id=f"srv_{uuid.uuid4()}",
            event_type=Event.EventType.COURSE_VIEWED,
            profile=profile,
            occurred_at=now,
            data={"courseId": "saryeoni"},
            source=Event.Source.SERVER,
        )
        migration = importlib.import_module("api.migrations.0002_analytics_event_fields")

        migration.clear_legacy_analytics_data(django_apps, None)

        self.assertFalse(Event.objects.filter(pk=unsafe.pk).exists())
        self.assertFalse(Event.objects.filter(pk=safe.pk).exists())
