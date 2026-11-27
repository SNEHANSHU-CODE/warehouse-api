from django.contrib.auth import get_user_model
from rest_framework import serializers

User = get_user_model()


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "role",
            "is_active",
            "date_joined",
            "last_login",
        ]
        read_only_fields = ["id", "date_joined", "last_login"]


class CreateUserSerializer(serializers.ModelSerializer):
    password = serializers.CharField(
        write_only=True,
        min_length=8,
        max_length=128,
        style={"input_type": "password"},
    )

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "password",
            "email",
            "first_name",
            "last_name",
            "role",
            "is_active",
        ]
        read_only_fields = ["id"]

    def validate_username(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned or any(ch.isspace() for ch in cleaned):
            raise serializers.ValidationError("Username cannot be empty or contain whitespace.")
        if User.objects.filter(username__iexact=cleaned).exists():
            raise serializers.ValidationError("A user with this username already exists.")
        return cleaned

    def validate_password(self, value: str) -> str:
        if not value.strip():
            raise serializers.ValidationError("Password cannot be blank.")
        return value

    def create(self, validated_data):
        password = validated_data.pop("password")
        user = User(**validated_data)
        user.set_password(password)
        user.save()
        return user


class UpdateUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            "email",
            "first_name",
            "last_name",
            "role",
            "is_active",
        ]

    def validate(self, attrs):
        instance: User = self.instance
        request = self.context.get("request")
        actor = getattr(request, "user", None)

        new_role = attrs.get("role", instance.role)
        new_active = attrs.get("is_active", instance.is_active)

        if actor and actor.pk == instance.pk:
            if new_role != User.Role.ADMIN:
                raise serializers.ValidationError(
                    {"role": "You cannot remove your own Admin role."}
                )
            if not new_active:
                raise serializers.ValidationError(
                    {"is_active": "You cannot deactivate your own account."}
                )

        was_active_admin = instance.role == User.Role.ADMIN and instance.is_active
        will_be_active_admin = new_role == User.Role.ADMIN and new_active
        if was_active_admin and not will_be_active_admin:
            other_active_admins = (
                User.objects.filter(role=User.Role.ADMIN, is_active=True)
                .exclude(pk=instance.pk)
                .exists()
            )
            if not other_active_admins:
                raise serializers.ValidationError(
                    "At least one active Admin account must remain in the system."
                )
        return attrs

    def update(self, instance, validated_data):
        role_changed = "role" in validated_data and validated_data["role"] != instance.role
        deactivated = (
            "is_active" in validated_data
            and instance.is_active
            and not validated_data["is_active"]
        )
        user = super().update(instance, validated_data)
        if role_changed or deactivated:
            user.bump_token_version()
        return user


class ResetPasswordSerializer(serializers.Serializer):
    password = serializers.CharField(
        write_only=True,
        min_length=8,
        max_length=128,
        style={"input_type": "password"},
    )

    def validate_password(self, value: str) -> str:
        if not value.strip():
            raise serializers.ValidationError("Password cannot be blank.")
        return value
