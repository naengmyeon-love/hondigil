from datetime import timedelta

from django.conf import settings
from django.contrib.sessions.models import Session
from django.core.management.base import BaseCommand
from django.utils import timezone

from api.models import AnonymousProfile
from api.services import purge_expired_analytics


class Command(BaseCommand):
    help = "Delete expired analytics, expired sessions, and unused blank profiles."

    def handle(self, *args, **options):
        now = timezone.now()
        deleted_analytics = purge_expired_analytics(now=now)
        deleted_sessions, _ = Session.objects.filter(expire_date__lt=now).delete()
        cutoff = now - timedelta(days=settings.ANALYTICS_RETENTION_DAYS)
        deleted_profiles, _ = (
            AnonymousProfile.objects.filter(
                nickname="",
                last_seen_at__lt=cutoff,
                activities__isnull=True,
                completions__isnull=True,
                events__isnull=True,
            )
            .distinct()
            .delete()
        )
        self.stdout.write(self.style.SUCCESS(
            "analytics=%d sessions=%d blank_profiles=%d"
            % (deleted_analytics, deleted_sessions, deleted_profiles)
        ))
