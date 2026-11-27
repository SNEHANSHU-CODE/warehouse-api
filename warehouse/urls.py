from django.urls import path

from warehouse.views import (
    AuditorDashboardView,
    LoadPalletView,
    ShuttleStatusView,
    UnloadPalletView,
    WarehouseStateView,
)

urlpatterns = [
    path("warehouse/state/", WarehouseStateView.as_view(), name="warehouse-state"),
    path("warehouse/load/", LoadPalletView.as_view(), name="warehouse-load"),
    path("warehouse/unload/", UnloadPalletView.as_view(), name="warehouse-unload"),
    path(
        "warehouse/locations/<str:location_code>/unload/",
        UnloadPalletView.as_view(),
        name="warehouse-location-unload",
    ),
    path("shuttle/", ShuttleStatusView.as_view(), name="shuttle-status"),
    path("auditor/dashboard/", AuditorDashboardView.as_view(), name="auditor-dashboard"),
]
