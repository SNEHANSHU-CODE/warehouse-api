from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Custom user model with explicit warehouse role and token versioning."""

    class Role(models.TextChoices):
        ADMIN = "admin", "Admin"
        AUDITOR = "auditor", "Auditor"
        TECHNICIAN = "technician", "Technician"

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.TECHNICIAN,
    )
    token_version = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    def bump_token_version(self) -> None:
        """Increment token_version to immediately invalidate existing JWT sessions."""
        self.token_version += 1
        self.save(update_fields=["token_version", "updated_at"])

    def __str__(self) -> str:
        return f"{self.username} ({self.role})"
