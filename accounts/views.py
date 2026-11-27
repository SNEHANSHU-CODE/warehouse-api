from django.contrib.auth import get_user_model
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from accounts.auth import (
    CustomTokenObtainPairSerializer,
    CustomTokenRefreshSerializer,
)
from accounts.permissions import IsAdminRole
from accounts.serializers import (
    CreateUserSerializer,
    ResetPasswordSerializer,
    UpdateUserSerializer,
    UserSerializer,
)

User = get_user_model()


class LoginView(TokenObtainPairView):
    permission_classes = [AllowAny]
    serializer_class = CustomTokenObtainPairSerializer


class RefreshView(TokenRefreshView):
    permission_classes = [AllowAny]
    serializer_class = CustomTokenRefreshSerializer


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(UserSerializer(request.user).data)


class UserViewSet(viewsets.ModelViewSet):
    """Admin-only user provisioning, role management, password reset, and access removal."""

    queryset = User.objects.all().order_by("username")
    permission_classes = [IsAdminRole]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_serializer_class(self):
        if self.action == "create":
            return CreateUserSerializer
        if self.action == "partial_update":
            return UpdateUserSerializer
        if self.action == "reset_password":
            return ResetPasswordSerializer
        return UserSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(UserSerializer(user).data)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.pk == request.user.pk:
            return Response(
                {"detail": "You cannot remove your own active admin account."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if instance.role == User.Role.ADMIN and instance.is_active:
            other_admins = (
                User.objects.filter(role=User.Role.ADMIN, is_active=True)
                .exclude(pk=instance.pk)
                .exists()
            )
            if not other_admins:
                return Response(
                    {"detail": "Cannot remove the last active Admin account."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        instance.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"], url_path="reset-password")
    def reset_password(self, request, pk=None):
        user = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user.set_password(serializer.validated_data["password"])
        user.token_version += 1
        user.save(update_fields=["password", "token_version", "updated_at"])
        return Response({"detail": f"Password updated for {user.username}."})
