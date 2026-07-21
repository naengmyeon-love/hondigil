"""Top-level URL configuration for Hondigil."""

from django.contrib import admin
from django.contrib.staticfiles.urls import staticfiles_urlpatterns
from django.urls import include, path

from api.analytics import analytics_dashboard

from .views import home


admin.site.site_header = "혼디길 서비스 관리"
admin.site.site_title = "혼디길 관리자"
admin.site.index_title = "운영 데이터"
admin.site.index_template = "admin/hondigil_index.html"

urlpatterns = [
    path("", home, name="home"),
    path("admin/analytics/", analytics_dashboard, name="analytics-dashboard"),
    path("admin/", admin.site.urls),
    path("api/v1/", include("api.urls")),
]

# Keep project-local visual assets available in development. Production serves the
# collected files from STATIC_ROOT through WhiteNoise.
urlpatterns += staticfiles_urlpatterns()
