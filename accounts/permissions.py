from rest_framework.permissions import BasePermission

from accounts.models import User


class IsAdminRole(BasePermission):
    """Allows access only to authenticated users with the Admin role."""

    message = "Admin role is required for this action."

    def has_permission(self, request, view) -> bool:
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.role == User.Role.ADMIN
        )


class IsAuditorOrAdmin(BasePermission):
    """Allows access to Auditor and Admin users."""

    message = "Auditor or Admin role is required for this resource."

    def has_permission(self, request, view) -> bool:
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.role in {User.Role.AUDITOR, User.Role.ADMIN}
        )


class IsTechnicianOrAdmin(BasePermission):
    """Allows stock write operations for Technician and Admin users."""

    message = "Technician or Admin role is required for stock operations."

    def has_permission(self, request, view) -> bool:
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.role in {User.Role.TECHNICIAN, User.Role.ADMIN}
        )
