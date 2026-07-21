"""Versioned API routes for Hondigil."""

from django.urls import path

from . import views


app_name = "api"

urlpatterns = [
    path("bootstrap/", views.BootstrapView.as_view(), name="bootstrap"),
    path("session/", views.SessionView.as_view(), name="session"),
    path("session/anonymous/", views.SessionView.as_view(), name="anonymous-session"),
    path("me/summary/", views.MeSummaryView.as_view(), name="me-summary"),
    path("me/nickname/", views.MeNicknameView.as_view(), name="me-nickname"),
    path("me/data/", views.MeDataView.as_view(), name="me-data"),
    path("me/analytics/", views.AnalyticsDataView.as_view(), name="me-analytics"),
    path("me/", views.MeView.as_view(), name="me"),
    path("courses/", views.CourseListView.as_view(), name="course-list"),
    path("courses/<slug:course_id>/", views.CourseDetailView.as_view(), name="course-detail"),
    path("restaurants/", views.RestaurantListView.as_view(), name="restaurant-list"),
    path("activities/active/", views.ActiveActivityView.as_view(), name="active-activity"),
    path("activities/", views.ActivityListView.as_view(), name="activity-list"),
    path("activities/<uuid:activity_id>/", views.ActivityDetailView.as_view(), name="activity-detail"),
    path("activities/<uuid:activity_id>/stop/", views.StopActivityView.as_view(), name="activity-stop"),
    path("activities/<uuid:activity_id>/verify-location/", views.LocationVerificationView.as_view(), name="verify-location"),
    path("activities/<uuid:activity_id>/location-verifications/", views.LocationVerificationView.as_view(), name="location-verifications"),
    path("activities/<uuid:activity_id>/verify-photo/", views.PhotoVerificationView.as_view(), name="verify-photo"),
    path("activities/<uuid:activity_id>/photo-verifications/", views.PhotoVerificationView.as_view(), name="photo-verifications"),
    path("activities/<uuid:activity_id>/complete/", views.CompleteActivityView.as_view(), name="activity-complete"),
    path("completions/", views.CompletionListView.as_view(), name="completion-list"),
    path("completions/<uuid:completion_id>/", views.CompletionDetailView.as_view(), name="completion-detail"),
    path("events/", views.EventView.as_view(), name="event-create"),
    path("events/batch/", views.EventBatchView.as_view(), name="event-batch"),
    path("analytics/session/", views.AnalyticsSessionView.as_view(), name="analytics-session"),
    path("events/health/", views.EventHealthView.as_view(), name="event-health"),
    path("health/", views.HealthView.as_view(), name="health"),
]
