from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class StorageLocation(models.Model):
    """Represents one cell in the 5x5 warehouse floor grid (A1 is transfer point)."""

    code = models.CharField(max_length=2, unique=True)
    col = models.CharField(max_length=1)
    row = models.PositiveSmallIntegerField()
    is_transfer_point = models.BooleanField(default=False)

    class Meta:
        ordering = ["row", "col"]

    def __str__(self) -> str:
        kind = "Transfer Point" if self.is_transfer_point else "Storage"
        return f"{self.code} ({kind})"


class Pallet(models.Model):
    """Represents a pallet currently stored in one of the 24 storage locations."""

    pallet_number = models.CharField(max_length=64, unique=True)
    barcode = models.CharField(max_length=128)
    item_name = models.CharField(max_length=255)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    location = models.OneToOneField(
        StorageLocation,
        on_delete=models.PROTECT,
        related_name="pallet",
    )
    loaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="loaded_pallets",
    )
    loaded_by_username = models.CharField(max_length=150, blank=True)
    loaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["location__row", "location__col"]

    def __str__(self) -> str:
        return f"{self.pallet_number} @ {self.location.code}"


class Shuttle(models.Model):
    """Represents the warehouse shuttle handling A1 <-> storage transfers."""

    class Status(models.TextChoices):
        IDLE = "IDLE", "Idle"
        ACTIVE = "ACTIVE", "Active"
        CHARGING = "CHARGING", "Charging"
        MAINTENANCE = "MAINTENANCE", "Maintenance"

    identifier = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=100, default="Primary Floor Shuttle")
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.IDLE,
    )
    battery_percentage = models.PositiveSmallIntegerField(
        default=88,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    current_location = models.CharField(max_length=10, default="A1")
    last_operation = models.CharField(max_length=255, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"{self.identifier} ({self.status}, {self.battery_percentage}%)"


class MovementLog(models.Model):
    """Immutable audit log of pallet LOAD and UNLOAD operations via transfer point A1."""

    class Action(models.TextChoices):
        LOAD = "LOAD", "Load"
        UNLOAD = "UNLOAD", "Unload"

    action = models.CharField(max_length=10, choices=Action.choices)
    pallet_number = models.CharField(max_length=64)
    barcode = models.CharField(max_length=128)
    item_name = models.CharField(max_length=255)
    quantity = models.PositiveIntegerField()
    location_code = models.CharField(max_length=2)
    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="movement_logs",
    )
    performed_by_username = models.CharField(max_length=150)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"{self.action} {self.pallet_number} ({self.location_code})"


class DailyOccupancySnapshot(models.Model):
    """Daily warehouse storage occupancy record used for 7-day trend reporting."""

    date = models.DateField(unique=True)
    occupied_count = models.PositiveSmallIntegerField()
    free_count = models.PositiveSmallIntegerField()
    total_capacity = models.PositiveSmallIntegerField(default=24)
    is_historical_sample = models.BooleanField(default=False)
    note = models.CharField(max_length=255, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["date"]

    def __str__(self) -> str:
        return f"{self.date}: {self.occupied_count}/{self.total_capacity} occupied"
