from django.contrib import admin
from django.urls import include, path

from warehouse.views import HealthView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("health/", HealthView.as_view(), name="health"),
    path("api/health/", HealthView.as_view(), name="api-health"),
    path("api/", include("accounts.urls")),
    path("api/", include("warehouse.urls")),
]
