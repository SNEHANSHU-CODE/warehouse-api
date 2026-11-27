from datetime import timedelta

from django.db import connection
from django.db.models import Sum
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAuditorOrAdmin, IsTechnicianOrAdmin
from warehouse.models import (
    DailyOccupancySnapshot,
    MovementLog,
    Pallet,
    StorageLocation,
)
from warehouse.serializers import (
    LoadPalletInputSerializer,
    MovementLogSerializer,
    PalletSerializer,
    ShuttleSerializer,
    StorageLocationSerializer,
    UnloadPalletInputSerializer,
)
from warehouse.services import (
    TOTAL_STORAGE_CAPACITY,
    WarehouseConflictError,
    WarehouseValidationError,
    ensure_default_shuttle,
    ensure_grid_locations,
    ensure_historical_snapshots,
    load_pallet,
    sync_today_snapshot,
    unload_pallet,
)


def _build_warehouse_state_payload() -> dict:
    ensure_grid_locations()
    shuttle = ensure_default_shuttle()
    locations = StorageLocation.objects.select_related("pallet").order_by("row", "col")
    occupied_count = sum(
        1 for loc in locations if not loc.is_transfer_point and hasattr(loc, "pallet")
    )
    free_count = TOTAL_STORAGE_CAPACITY - occupied_count
    return {
        "grid": {
            "cols": ["A", "B", "C", "D", "E"],
            "rows": [1, 2, 3, 4, 5],
            "transfer_point": "A1",
        },
        "summary": {
            "total_storage": TOTAL_STORAGE_CAPACITY,
            "occupied_count": occupied_count,
            "free_count": free_count,
            "occupancy_percentage": round((occupied_count / TOTAL_STORAGE_CAPACITY) * 100, 1),
        },
        "locations": StorageLocationSerializer(locations, many=True).data,
        "shuttle": ShuttleSerializer(shuttle).data,
        "server_time": timezone.now().isoformat(),
    }


class HealthView(APIView):
    """Unauthenticated readiness/health endpoint verifying database connectivity."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        return Response({"status": "ok", "service": "warehouse-api"})


class PingView(APIView):
    """Lightweight unauthenticated keep-alive endpoint supporting GET and HEAD."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response({"message": "pong"})

    def head(self, request):
        return Response(status=status.HTTP_200_OK)


class WarehouseStateView(APIView):
    """Returns full 5x5 warehouse state, occupancy counts, and shuttle summary."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(_build_warehouse_state_payload())


class LoadPalletView(APIView):
    """Loads a pallet at transfer point A1 and places it in a free storage slot."""

    permission_classes = [IsTechnicianOrAdmin]

    def post(self, request):
        serializer = LoadPalletInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        try:
            pallet, _ = load_pallet(
                pallet_number=data["pallet_number"],
                barcode=data["barcode"],
                item_name=data["item_name"],
                quantity=data["quantity"],
                location_code=data["location_code"],
                actor=request.user,
            )
        except WarehouseValidationError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except WarehouseConflictError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)

        payload = _build_warehouse_state_payload()
        payload["message"] = (
            f"Pallet {pallet.pallet_number} received at A1 and transferred to {pallet.location.code}."
        )
        payload["loaded_pallet"] = PalletSerializer(pallet).data
        return Response(payload, status=status.HTTP_201_CREATED)


class UnloadPalletView(APIView):
    """Unloads a pallet from a storage location back to A1 and removes it from stock."""

    permission_classes = [IsTechnicianOrAdmin]

    def post(self, request, location_code=None):
        code = location_code
        if code is None:
            serializer = UnloadPalletInputSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            code = serializer.validated_data["location_code"]

        try:
            unloaded, _ = unload_pallet(location_code=code, actor=request.user)
        except WarehouseValidationError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except WarehouseConflictError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)

        payload = _build_warehouse_state_payload()
        payload["message"] = (
            f"Pallet {unloaded['pallet_number']} returned from {unloaded['location_code']} to A1 and left stock."
        )
        payload["unloaded_pallet"] = unloaded
        return Response(payload, status=status.HTTP_200_OK)


class ShuttleStatusView(APIView):
    """Returns database-backed shuttle identifier, status, and battery percentage."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        shuttle = ensure_default_shuttle()
        return Response(ShuttleSerializer(shuttle).data)


class AuditorDashboardView(APIView):
    """Read-only analytics, 7-day occupancy history, pallet inventory, and activity logs."""

    permission_classes = [IsAuditorOrAdmin]

    def get(self, request):
        ensure_grid_locations()
        ensure_historical_snapshots()
        sync_today_snapshot()

        pallets = Pallet.objects.select_related("location", "loaded_by").order_by(
            "location__row", "location__col"
        )
        occupied_count = pallets.count()
        free_count = TOTAL_STORAGE_CAPACITY - occupied_count
        total_units = pallets.aggregate(total=Sum("quantity"))["total"] or 0
        unique_barcodes = pallets.values("barcode").distinct().count()

        today = timezone.localdate()
        start_date = today - timedelta(days=6)
        snapshots_by_date = {
            snap.date: snap
            for snap in DailyOccupancySnapshot.objects.filter(date__gte=start_date, date__lte=today)
        }

        history_7_days = []
        last_known_occupied = 0
        for offset in range(7):
            current_date = start_date + timedelta(days=offset)
            is_today = current_date == today
            if is_today:
                occ = occupied_count
                free = free_count
                is_sample = False
                note = "Live current warehouse occupancy"
            elif current_date in snapshots_by_date:
                snap = snapshots_by_date[current_date]
                occ = snap.occupied_count
                free = snap.free_count
                is_sample = snap.is_historical_sample
                note = snap.note
                last_known_occupied = occ
            else:
                occ = last_known_occupied
                free = TOTAL_STORAGE_CAPACITY - occ
                is_sample = True
                note = "Carried forward from previous closing occupancy"

            history_7_days.append(
                {
                    "date": current_date.isoformat(),
                    "label": "Today" if is_today else current_date.strftime("%b %d"),
                    "occupied_count": occ,
                    "free_count": free,
                    "total_capacity": TOTAL_STORAGE_CAPACITY,
                    "occupancy_percentage": round((occ / TOTAL_STORAGE_CAPACITY) * 100, 1),
                    "is_live_today": is_today,
                    "is_historical_sample": is_sample,
                    "note": note,
                }
            )

        recent_movements = MovementLog.objects.all()[:25]

        return Response(
            {
                "summary": {
                    "total_capacity": TOTAL_STORAGE_CAPACITY,
                    "occupied_count": occupied_count,
                    "free_count": free_count,
                    "occupancy_percentage": round(
                        (occupied_count / TOTAL_STORAGE_CAPACITY) * 100, 1
                    ),
                    "total_units": total_units,
                    "unique_skus": unique_barcodes,
                },
                "history_definition": (
                    "Each daily point reports storage slots out of 24 total capacity "
                    "(excluding transfer point A1). Days T-6 through T-1 show seeded daily "
                    "closing snapshots; Today reflects the live current pallet count."
                ),
                "history_7_days": history_7_days,
                "pallets": PalletSerializer(pallets, many=True).data,
                "recent_movements": MovementLogSerializer(recent_movements, many=True).data,
            }
        )
