import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from warehouse.models import MovementLog, Pallet, StorageLocation
from warehouse.services import (
    ensure_default_shuttle,
    ensure_grid_locations,
    ensure_historical_snapshots,
    sync_today_snapshot,
)

User = get_user_model()

SAMPLE_PALLETS = [
    ("A2", "PLT-1001", "8901001001011", "Hydraulic Valve Kit", 24),
    ("B1", "PLT-1002", "8901001001028", "Industrial Bearing Pack", 48),
    ("B3", "PLT-1003", "8901001001035", "Servo Motor Assembly", 12),
    ("C2", "PLT-1004", "8901001001042", "Optical Proximity Sensors", 120),
    ("C4", "PLT-1005", "8901001001059", "24V Power Supply Units", 30),
    ("D1", "PLT-1006", "8901001001066", "Stainless Steel Fasteners", 500),
    ("D5", "PLT-1007", "8901001001073", "Conveyor Roller Modules", 16),
    ("E2", "PLT-1008", "8901001001080", "PLC Controller Boards", 18),
    ("E4", "PLT-1009", "8901001001097", "Safety Light Curtains", 10),
]


class Command(BaseCommand):
    help = "Idempotently seed demo users, 5x5 warehouse floor, shuttle, sample pallets, and 7-day history."

    def _upsert_demo_user(self, *, username: str, password: str, role: str, first_name: str):
        user, created = User.objects.get_or_create(
            username=username,
            defaults={
                "role": role,
                "is_active": True,
                "first_name": first_name,
                "last_name": "Demo",
            },
        )
        changed_fields = []
        if created:
            user.set_password(password)
            user.save()
            return user

        if user.role != role:
            user.role = role
            changed_fields.append("role")
        if not user.is_active:
            user.is_active = True
            changed_fields.append("is_active")
        if not user.check_password(password):
            user.set_password(password)
            user.token_version += 1
            changed_fields.extend(["password", "token_version"])
        if changed_fields:
            changed_fields.append("updated_at")
            user.save(update_fields=changed_fields)
        return user

    @transaction.atomic
    def handle(self, *args, **options):
        admin_username = os.environ.get("EVAL_ADMIN_USERNAME", "demo_admin").strip() or "demo_admin"
        auditor_username = os.environ.get("EVAL_AUDITOR_USERNAME", "demo_auditor").strip() or "demo_auditor"
        tech_username = os.environ.get("EVAL_TECHNICIAN_USERNAME", "demo_technician").strip() or "demo_technician"

        admin_password = os.environ.get("EVAL_ADMIN_PASSWORD", "")
        auditor_password = os.environ.get("EVAL_AUDITOR_PASSWORD", "")
        tech_password = os.environ.get("EVAL_TECHNICIAN_PASSWORD", "")

        missing = [
            name
            for name, val in (
                ("EVAL_ADMIN_PASSWORD", admin_password),
                ("EVAL_AUDITOR_PASSWORD", auditor_password),
                ("EVAL_TECHNICIAN_PASSWORD", tech_password),
            )
            if not val.strip()
        ]
        if missing:
            raise CommandError(
                f"Missing required demo password environment variables: {', '.join(missing)}"
            )

        self._upsert_demo_user(
            username=admin_username,
            password=admin_password,
            role=User.Role.ADMIN,
            first_name="Admin",
        )
        self._upsert_demo_user(
            username=auditor_username,
            password=auditor_password,
            role=User.Role.AUDITOR,
            first_name="Auditor",
        )
        tech_user = self._upsert_demo_user(
            username=tech_username,
            password=tech_password,
            role=User.Role.TECHNICIAN,
            first_name="Technician",
        )

        ensure_grid_locations()
        ensure_default_shuttle()

        # Only populate synthetic stock on a genuinely empty warehouse so repeated runs
        # preserve existing inventory changes and non-demo records.
        if Pallet.objects.count() == 0 and MovementLog.objects.count() == 0:
            locations_by_code = {
                loc.code: loc for loc in StorageLocation.objects.all()
            }
            for loc_code, pallet_number, barcode, item_name, qty in SAMPLE_PALLETS:
                loc = locations_by_code[loc_code]
                Pallet.objects.create(
                    pallet_number=pallet_number,
                    barcode=barcode,
                    item_name=item_name,
                    quantity=qty,
                    location=loc,
                    loaded_by=tech_user,
                    loaded_by_username=tech_user.username,
                )
                MovementLog.objects.create(
                    action=MovementLog.Action.LOAD,
                    pallet_number=pallet_number,
                    barcode=barcode,
                    item_name=item_name,
                    quantity=qty,
                    location_code=loc_code,
                    performed_by=tech_user,
                    performed_by_username=tech_user.username,
                )

        ensure_historical_snapshots()
        sync_today_snapshot()

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded demo accounts ({admin_username}, {auditor_username}, {tech_username}) "
                f"and warehouse state ({Pallet.objects.count()}/24 slots occupied)."
            )
        )
