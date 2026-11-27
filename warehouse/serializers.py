from rest_framework import serializers

from warehouse.models import (
    DailyOccupancySnapshot,
    MovementLog,
    Pallet,
    Shuttle,
    StorageLocation,
)


class PalletSerializer(serializers.ModelSerializer):
    location_code = serializers.CharField(source="location.code", read_only=True)
    loaded_by_username = serializers.CharField(read_only=True)

    class Meta:
        model = Pallet
        fields = [
            "id",
            "pallet_number",
            "barcode",
            "item_name",
            "quantity",
            "location_code",
            "loaded_by_username",
            "loaded_at",
        ]


class StorageLocationSerializer(serializers.ModelSerializer):
    status = serializers.SerializerMethodField()
    pallet = serializers.SerializerMethodField()

    class Meta:
        model = StorageLocation
        fields = [
            "code",
            "col",
            "row",
            "is_transfer_point",
            "status",
            "pallet",
        ]

    def get_status(self, obj: StorageLocation) -> str:
        if obj.is_transfer_point:
            return "TRANSFER_POINT"
        return "OCCUPIED" if hasattr(obj, "pallet") else "FREE"

    def get_pallet(self, obj: StorageLocation):
        if obj.is_transfer_point or not hasattr(obj, "pallet"):
            return None
        return PalletSerializer(obj.pallet).data


class LoadPalletInputSerializer(serializers.Serializer):
    pallet_number = serializers.CharField(max_length=64)
    barcode = serializers.CharField(max_length=128)
    item_name = serializers.CharField(max_length=255)
    quantity = serializers.IntegerField(min_value=1, max_value=1_000_000)
    location_code = serializers.CharField(max_length=2)

    def _validate_non_blank(self, value: str, field_label: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError(f"{field_label} cannot be blank.")
        return cleaned

    def validate_pallet_number(self, value: str) -> str:
        return self._validate_non_blank(value, "Pallet number")

    def validate_barcode(self, value: str) -> str:
        return self._validate_non_blank(value, "Barcode")

    def validate_item_name(self, value: str) -> str:
        return self._validate_non_blank(value, "Item/product name")

    def validate_location_code(self, value: str) -> str:
        cleaned = value.strip().upper()
        if cleaned == "A1":
            raise serializers.ValidationError(
                "A1 is the transfer point. Choose a storage location (A2-E5)."
            )
        return cleaned


class UnloadPalletInputSerializer(serializers.Serializer):
    location_code = serializers.CharField(max_length=2)

    def validate_location_code(self, value: str) -> str:
        cleaned = value.strip().upper()
        if not cleaned:
            raise serializers.ValidationError("Location code is required.")
        return cleaned


class ShuttleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Shuttle
        fields = [
            "identifier",
            "name",
            "status",
            "battery_percentage",
            "current_location",
            "last_operation",
            "updated_at",
        ]


class MovementLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = MovementLog
        fields = [
            "id",
            "action",
            "pallet_number",
            "barcode",
            "item_name",
            "quantity",
            "location_code",
            "performed_by_username",
            "created_at",
        ]


class DailyOccupancySnapshotSerializer(serializers.ModelSerializer):
    occupancy_percentage = serializers.SerializerMethodField()

    class Meta:
        model = DailyOccupancySnapshot
        fields = [
            "date",
            "occupied_count",
            "free_count",
            "total_capacity",
            "occupancy_percentage",
            "is_historical_sample",
            "note",
        ]

    def get_occupancy_percentage(self, obj: DailyOccupancySnapshot) -> float:
        if obj.total_capacity == 0:
            return 0.0
        return round((obj.occupied_count / obj.total_capacity) * 100, 1)
