from django.contrib.auth import get_user_model
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken
from rest_framework_simplejwt.serializers import (
    TokenObtainPairSerializer,
    TokenRefreshSerializer,
)
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.serializers import UserSerializer

User = get_user_model()


class VersionedJWTAuthentication(JWTAuthentication):
    """Validates JWT tokens against user active status and token_version."""

    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        if not user.is_active:
            raise AuthenticationFailed(
                "User account is disabled.",
                code="user_inactive",
            )
        token_version = validated_token.get("token_version")
        if token_version != user.token_version:
            raise AuthenticationFailed(
                "Session has been invalidated. Please sign in again.",
                code="token_invalidated",
            )
        return user


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    """Embeds role and token_version claims and returns serialized user data."""

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token["username"] = user.username
        token["role"] = user.role
        token["token_version"] = user.token_version
        return token

    def validate(self, attrs):
        data = super().validate(attrs)
        data["user"] = UserSerializer(self.user).data
        return data


class CustomTokenRefreshSerializer(TokenRefreshSerializer):
    """Ensures refreshed access tokens stay bound to an active user's token_version."""

    def validate(self, attrs):
        refresh = RefreshToken(attrs["refresh"])
        user_id = refresh.get("user_id")
        try:
            user = User.objects.get(pk=user_id)
        except User.DoesNotExist as exc:
            raise InvalidToken("User no longer exists.") from exc

        if not user.is_active:
            raise InvalidToken("User account is disabled.")

        if refresh.get("token_version") != user.token_version:
            raise InvalidToken("Session has been invalidated. Please sign in again.")

        access = refresh.access_token
        access["username"] = user.username
        access["role"] = user.role
        access["token_version"] = user.token_version
        return {"access": str(access)}
