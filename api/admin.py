from django.contrib import admin

from .models import (
    Activity,
    AnonymousProfile,
    Completion,
    Course,
    Event,
    Restaurant,
    VerificationAttempt,
)


class ReadOnlyAdminMixin:
    """Keep operational/audit records inspectable but immutable in admin."""

    def get_readonly_fields(self, request, obj=None):
        return tuple(field.name for field in self.model._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "type", "distance", "difficulty", "region", "sort_order", "active")
    list_editable = ("sort_order", "active")
    list_filter = ("type", "difficulty", "active", "region")
    search_fields = ("id", "name", "region", "description")
    ordering = ("sort_order", "name")


@admin.register(Restaurant)
class RestaurantAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "category", "distance", "course_names", "sort_order", "active")
    list_editable = ("sort_order", "active")
    list_filter = ("category", "active")
    search_fields = ("id", "name", "category", "menu", "query")
    filter_horizontal = ("courses",)
    ordering = ("sort_order", "name")

    @admin.display(description="연결 코스")
    def course_names(self, obj):
        return ", ".join(obj.courses.order_by("sort_order").values_list("name", flat=True))


@admin.register(AnonymousProfile)
class AnonymousProfileAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ("anonymous_identifier", "nickname", "created_at", "last_seen_at")
    search_fields = ("=id", "nickname")
    date_hierarchy = "created_at"
    ordering = ("-last_seen_at",)

    @admin.display(description="익명 ID")
    def anonymous_identifier(self, obj):
        return obj.anonymous_id


@admin.register(Activity)
class ActivityAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ("id", "profile", "course", "status", "started_at", "completed_at")
    list_filter = ("status", "course")
    search_fields = ("=id", "profile__nickname", "=profile__id", "course__name")
    date_hierarchy = "started_at"
    list_select_related = ("profile", "course")


@admin.register(VerificationAttempt)
class VerificationAttemptAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ("request_id", "activity", "kind", "result", "distance_m", "created_at")
    list_filter = ("kind", "result", "created_at")
    search_fields = ("request_id", "=activity__id", "activity__profile__nickname")
    date_hierarchy = "created_at"
    list_select_related = ("activity", "activity__profile", "activity__course")


@admin.register(Completion)
class CompletionAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ("id", "profile", "course_name", "distance", "duration_ms", "completed_at")
    list_filter = ("course", "completed_at")
    search_fields = ("=id", "profile__nickname", "=profile__id", "course_name")
    date_hierarchy = "completed_at"
    list_select_related = ("profile", "course", "activity")


@admin.register(Event)
class EventAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ("request_id", "event_type", "profile", "course", "restaurant", "source", "occurred_at")
    list_filter = ("event_type", "source", "course", "received_at")
    search_fields = ("request_id", "anonymous_id", "nickname", "profile__nickname")
    date_hierarchy = "received_at"
    list_select_related = ("profile", "course", "restaurant")

    def has_view_permission(self, request, obj=None):
        """Raw pseudonymous events are restricted to superusers."""

        return bool(request.user.is_active and request.user.is_superuser)

    def has_module_permission(self, request):
        return self.has_view_permission(request)
