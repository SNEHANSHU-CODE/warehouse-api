from django.contrib import admin
from django.urls import include, path

from warehouse.views import HealthView, PingView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("health/", HealthView.as_view(), name="health"),
    path("api/health/", HealthView.as_view(), name="api-health"),
    path("api/ping", PingView.as_view(), name="api-ping"),
    path("api/ping/", PingView.as_view(), name="api-ping-slash"),
    path("api/", include("accounts.urls")),
    path("api/", include("warehouse.urls")),
]
