from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from warehouse.models import (
    DailyOccupancySnapshot,
    MovementLog,
    Pallet,
    Shuttle,
    StorageLocation,
)

GRID_COLS = ("A", "B", "C", "D", "E")
GRID_ROWS = (1, 2, 3, 4, 5)
TOTAL_STORAGE_CAPACITY = 24
HISTORICAL_SAMPLE_OCCUPIED = (7, 10, 12, 8, 13, 11)


class WarehouseValidationError(Exception):
    """Raised for invalid load/unload parameters (HTTP 400)."""


class WarehouseConflictError(Exception):
    """Raised when warehouse state prevents an operation (HTTP 409)."""


def ensure_grid_locations() -> None:
    """Create all 25 grid cells (A1..E5) if they do not already exist."""
    existing_codes = set(StorageLocation.objects.values_list("code", flat=True))
    to_create = []
    for row in GRID_ROWS:
        for col in GRID_COLS:
            code = f"{col}{row}"
            if code not in existing_codes:
                to_create.append(
                    StorageLocation(
                        code=code,
                        col=col,
                        row=row,
                        is_transfer_point=(code == "A1"),
                    )
                )
    if to_create:
        StorageLocation.objects.bulk_create(to_create, ignore_conflicts=True)


def ensure_default_shuttle() -> Shuttle:
    """Ensure the single floor shuttle record exists in the database."""
    shuttle, _ = Shuttle.objects.get_or_create(
        identifier="SH-01",
        defaults={
            "name": "Primary Floor Shuttle",
            "status": Shuttle.Status.IDLE,
            "battery_percentage": 88,
            "current_location": "A1",
            "last_operation": "Ready at transfer point A1",
        },
    )
    return shuttle


def sync_today_snapshot() -> DailyOccupancySnapshot:
    """Upsert today's occupancy snapshot from live Pallet count."""
    today = timezone.localdate()
    occupied = Pallet.objects.count()
    free = max(0, TOTAL_STORAGE_CAPACITY - occupied)
    snapshot, _ = DailyOccupancySnapshot.objects.update_or_create(
        date=today,
        defaults={
            "occupied_count": occupied,
            "free_count": free,
            "total_capacity": TOTAL_STORAGE_CAPACITY,
            "is_historical_sample": False,
            "note": "Live current-day occupancy",
        },
    )
    return snapshot


def ensure_historical_snapshots() -> None:
    """Seed deterministic 6-day historical snapshots for T-6..T-1 if missing."""
    today = timezone.localdate()
    for offset, occupied in enumerate(HISTORICAL_SAMPLE_OCCUPIED, start=0):
        days_ago = len(HISTORICAL_SAMPLE_OCCUPIED) - offset
        target_date = today - timedelta(days=days_ago)
        DailyOccupancySnapshot.objects.get_or_create(
            date=target_date,
            defaults={
                "occupied_count": occupied,
                "free_count": TOTAL_STORAGE_CAPACITY - occupied,
                "total_capacity": TOTAL_STORAGE_CAPACITY,
                "is_historical_sample": True,
                "note": "Seeded historical daily closing snapshot",
            },
        )


def load_pallet(
    *,
    pallet_number: str,
    barcode: str,
    item_name: str,
    quantity: int,
    location_code: str,
    actor,
) -> tuple[Pallet, Shuttle]:
    """Atomically validate and transfer a pallet from A1 to a free storage location."""
    ensure_grid_locations()
    ensure_default_shuttle()

    normalized_code = location_code.strip().upper()
    normalized_pallet = pallet_number.strip()
    normalized_barcode = barcode.strip()
    normalized_item = item_name.strip()

    with transaction.atomic():
        try:
            location = StorageLocation.objects.select_for_update().get(code=normalized_code)
        except StorageLocation.DoesNotExist as exc:
            raise WarehouseValidationError(
                f"Location '{normalized_code}' does not exist in the 5x5 grid (A1-E5)."
            ) from exc

        if location.is_transfer_point:
            raise WarehouseValidationError(
                "Location A1 is the transfer point and cannot be used as permanent storage."
            )

        if Pallet.objects.filter(location=location).exists():
            raise WarehouseConflictError(
                f"Storage location {location.code} is already occupied."
            )

        if Pallet.objects.filter(pallet_number__iexact=normalized_pallet).exists():
            raise WarehouseConflictError(
                f"Pallet number '{normalized_pallet}' is already stored in the warehouse."
            )

        try:
            pallet = Pallet.objects.create(
                pallet_number=normalized_pallet,
                barcode=normalized_barcode,
                item_name=normalized_item,
                quantity=quantity,
                location=location,
                loaded_by=actor,
                loaded_by_username=actor.username if actor else "system",
            )
        except IntegrityError as exc:
            raise WarehouseConflictError(
                f"Unable to load pallet '{normalized_pallet}' into {location.code} due to a conflict."
            ) from exc

        MovementLog.objects.create(
            action=MovementLog.Action.LOAD,
            pallet_number=pallet.pallet_number,
            barcode=pallet.barcode,
            item_name=pallet.item_name,
            quantity=pallet.quantity,
            location_code=location.code,
            performed_by=actor,
            performed_by_username=actor.username if actor else "system",
        )

        shuttle = Shuttle.objects.select_for_update().get(identifier="SH-01")
        shuttle.current_location = "A1"
        shuttle.last_operation = f"Loaded {pallet.pallet_number}: A1 -> {location.code}"
        shuttle.save(update_fields=["current_location", "last_operation", "updated_at"])

        sync_today_snapshot()
        return pallet, shuttle


def unload_pallet(*, location_code: str, actor) -> tuple[dict, Shuttle]:
    """Atomically return a stored pallet to A1 and remove it from warehouse stock."""
    ensure_grid_locations()
    ensure_default_shuttle()

    normalized_code = location_code.strip().upper()

    with transaction.atomic():
        try:
            location = StorageLocation.objects.select_for_update().get(code=normalized_code)
        except StorageLocation.DoesNotExist as exc:
            raise WarehouseValidationError(
                f"Location '{normalized_code}' does not exist in the 5x5 grid (A1-E5)."
            ) from exc

        if location.is_transfer_point:
            raise WarehouseValidationError(
                "Location A1 is the transient transfer point and holds no stored pallet to unload."
            )

        pallet = Pallet.objects.select_for_update().filter(location=location).first()
        if pallet is None:
            raise WarehouseConflictError(
                f"Storage location {location.code} is already free."
            )

        unloaded_summary = {
            "pallet_number": pallet.pallet_number,
            "barcode": pallet.barcode,
            "item_name": pallet.item_name,
            "quantity": pallet.quantity,
            "location_code": location.code,
        }

        MovementLog.objects.create(
            action=MovementLog.Action.UNLOAD,
            pallet_number=pallet.pallet_number,
            barcode=pallet.barcode,
            item_name=pallet.item_name,
            quantity=pallet.quantity,
            location_code=location.code,
            performed_by=actor,
            performed_by_username=actor.username if actor else "system",
        )

        pallet.delete()

        shuttle = Shuttle.objects.select_for_update().get(identifier="SH-01")
        shuttle.current_location = "A1"
        shuttle.last_operation = (
            f"Unloaded {unloaded_summary['pallet_number']}: {location.code} -> A1"
        )
        shuttle.save(update_fields=["current_location", "last_operation", "updated_at"])

        sync_today_snapshot()
        return unloaded_summary, shuttle
