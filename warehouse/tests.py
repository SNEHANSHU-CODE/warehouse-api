import os
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from warehouse.models import DailyOccupancySnapshot, MovementLog, Pallet, StorageLocation

User = get_user_model()


class WarehouseSystemTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.env_vars = {
            "EVAL_ADMIN_USERNAME": "demo_admin",
            "EVAL_ADMIN_PASSWORD": "AdminTestPassword123!",
            "EVAL_AUDITOR_USERNAME": "demo_auditor",
            "EVAL_AUDITOR_PASSWORD": "AuditorTestPassword123!",
            "EVAL_TECHNICIAN_USERNAME": "demo_technician",
            "EVAL_TECHNICIAN_PASSWORD": "TechTestPassword123!",
        }
        with patch.dict(os.environ, self.env_vars):
            call_command("seed_demo")

    def _login(self, username: str, password: str) -> str:
        res = self.client.post(
            "/api/auth/login/",
            {"username": username, "password": password},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        return res.data["access"]

    def test_health_endpoint_unauthenticated(self):
        res = self.client.get("/health/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["status"], "ok")

    def test_ping_endpoint_supports_get_and_head_unauthenticated(self):
        get_res = self.client.get("/api/ping")
        self.assertEqual(get_res.status_code, status.HTTP_200_OK)
        self.assertEqual(get_res.data, {"message": "pong"})

        head_res = self.client.head("/api/ping")
        self.assertEqual(head_res.status_code, status.HTTP_200_OK)

    def test_seed_demo_is_idempotent_and_preserves_custom_data(self):
        self.assertEqual(StorageLocation.objects.count(), 25)
        self.assertEqual(Pallet.objects.count(), 9)
        self.assertEqual(DailyOccupancySnapshot.objects.count(), 7)

        custom_user = User.objects.create_user(
            username="extra_operator",
            password="ExtraPassword123!",
            role=User.Role.TECHNICIAN,
        )
        # Re-running seed_demo must not duplicate accounts or delete custom users.
        with patch.dict(os.environ, self.env_vars):
            call_command("seed_demo")

        self.assertEqual(User.objects.filter(username="demo_admin").count(), 1)
        self.assertTrue(User.objects.filter(pk=custom_user.pk).exists())
        self.assertEqual(Pallet.objects.count(), 9)

    def test_role_permissions_enforced_on_backend(self):
        auditor_token = self._login("demo_auditor", "AuditorTestPassword123!")
        tech_token = self._login("demo_technician", "TechTestPassword123!")
        admin_token = self._login("demo_admin", "AdminTestPassword123!")

        # Auditor can read map, shuttle, and dashboard, but cannot load/unload/manage users
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {auditor_token}")
        self.assertEqual(self.client.get("/api/warehouse/state/").status_code, 200)
        self.assertEqual(self.client.get("/api/shuttle/").status_code, 200)
        self.assertEqual(self.client.get("/api/auditor/dashboard/").status_code, 200)
        self.assertEqual(
            self.client.post(
                "/api/warehouse/load/",
                {
                    "pallet_number": "PLT-9999",
                    "barcode": "123456",
                    "item_name": "Test Item",
                    "quantity": 5,
                    "location_code": "A3",
                },
                format="json",
            ).status_code,
            403,
        )
        self.assertEqual(self.client.post("/api/warehouse/locations/A2/unload/").status_code, 403)
        self.assertEqual(self.client.get("/api/users/").status_code, 403)

        # Technician can view map & shuttle and load/unload, but cannot view dashboard or manage users
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tech_token}")
        self.assertEqual(self.client.get("/api/warehouse/state/").status_code, 200)
        self.assertEqual(self.client.get("/api/shuttle/").status_code, 200)
        self.assertEqual(self.client.get("/api/auditor/dashboard/").status_code, 403)
        self.assertEqual(self.client.get("/api/users/").status_code, 403)

        # Admin can access all endpoints
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {admin_token}")
        self.assertEqual(self.client.get("/api/auditor/dashboard/").status_code, 200)
        self.assertEqual(self.client.get("/api/users/").status_code, 200)

    def test_load_unload_validation_and_conflicts(self):
        tech_token = self._login("demo_technician", "TechTestPassword123!")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tech_token}")

        # Cannot load into transfer point A1
        res_a1 = self.client.post(
            "/api/warehouse/load/",
            {
                "pallet_number": "PLT-2001",
                "barcode": "9990001",
                "item_name": "Transfer Test",
                "quantity": 10,
                "location_code": "A1",
            },
            format="json",
        )
        self.assertEqual(res_a1.status_code, 400)

        # Cannot load into already-occupied slot A2
        res_occupied = self.client.post(
            "/api/warehouse/load/",
            {
                "pallet_number": "PLT-2001",
                "barcode": "9990001",
                "item_name": "Collision Test",
                "quantity": 10,
                "location_code": "A2",
            },
            format="json",
        )
        self.assertEqual(res_occupied.status_code, 409)

        # Load into free slot A3 succeeds
        res_load = self.client.post(
            "/api/warehouse/load/",
            {
                "pallet_number": "PLT-2001",
                "barcode": "9990001",
                "item_name": "Stepper Driver",
                "quantity": 15,
                "location_code": "A3",
            },
            format="json",
        )
        self.assertEqual(res_load.status_code, 201)
        self.assertEqual(res_load.data["summary"]["occupied_count"], 10)
        self.assertEqual(res_load.data["summary"]["free_count"], 14)

        # Duplicate pallet number in another free slot fails
        res_dup = self.client.post(
            "/api/warehouse/load/",
            {
                "pallet_number": "PLT-2001",
                "barcode": "9990001",
                "item_name": "Stepper Driver",
                "quantity": 15,
                "location_code": "A4",
            },
            format="json",
        )
        self.assertEqual(res_dup.status_code, 409)

        # Unload from A3 succeeds and updates stock + log
        res_unload = self.client.post("/api/warehouse/locations/A3/unload/")
        self.assertEqual(res_unload.status_code, 200)
        self.assertEqual(res_unload.data["summary"]["occupied_count"], 9)
        self.assertEqual(MovementLog.objects.filter(pallet_number="PLT-2001").count(), 2)

        # Unloading empty slot fails
        res_empty = self.client.post("/api/warehouse/locations/A3/unload/")
        self.assertEqual(res_empty.status_code, 409)

    def test_admin_user_lifecycle_and_token_invalidation(self):
        admin_token = self._login("demo_admin", "AdminTestPassword123!")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {admin_token}")

        # Create technician
        create_res = self.client.post(
            "/api/users/",
            {
                "username": "new_tech",
                "password": "TempPassword123!",
                "role": "technician",
            },
            format="json",
        )
        self.assertEqual(create_res.status_code, 201)
        user_id = create_res.data["id"]

        # New technician logs in
        new_tech_token = self._login("new_tech", "TempPassword123!")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {new_tech_token}")
        self.assertEqual(self.client.get("/api/warehouse/state/").status_code, 200)

        # Admin resets password -> old token must be invalidated immediately
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {admin_token}")
        reset_res = self.client.post(
            f"/api/users/{user_id}/reset-password/",
            {"password": "NewPassword456!"},
            format="json",
        )
        self.assertEqual(reset_res.status_code, 200)

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {new_tech_token}")
        self.assertEqual(self.client.get("/api/warehouse/state/").status_code, 401)

        # Login with new password succeeds
        updated_token = self._login("new_tech", "NewPassword456!")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {updated_token}")
        self.assertEqual(self.client.get("/api/warehouse/state/").status_code, 200)

        # Admin removes user access
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {admin_token}")
        del_res = self.client.delete(f"/api/users/{user_id}/")
        self.assertEqual(del_res.status_code, 204)

        # Old token rejected and login rejected
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {updated_token}")
        self.assertEqual(self.client.get("/api/warehouse/state/").status_code, 401)
