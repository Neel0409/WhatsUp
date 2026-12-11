from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.forms import PasswordResetForm
from django.db.models import Q
from django.utils import timezone
from rest_framework import generics, permissions, status
from rest_framework.authtoken.models import Token
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import RegisterSerializer, UserProfileSerializer, UserPublicSerializer

User = get_user_model()


class RegisterView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        token, _ = Token.objects.get_or_create(user=user)
        return Response(
            {
                "token": token.key,
                "user": UserProfileSerializer(user, context={"request": request}).data,
            },
            status=status.HTTP_201_CREATED,
        )


class LoginView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        identifier = request.data.get("identifier") or request.data.get("username") or request.data.get("email")
        password = request.data.get("password")
        if not identifier or not password:
            return Response(
                {"detail": "Email/username and password are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user_obj = User.objects.filter(
            Q(username__iexact=identifier) | Q(email__iexact=identifier)
        ).first()
        user = (
            authenticate(request, username=user_obj.username, password=password)
            if user_obj
            else None
        )
        if not user:
            return Response(
                {"detail": "Invalid credentials."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        if getattr(user, "is_suspended", False) or not user.is_active:
            return Response(
                {"detail": "This account has been suspended or deactivated."},
                status=status.HTTP_403_FORBIDDEN,
            )

        login(request, user)
        user.is_online = True
        user.last_seen = timezone.now()
        user.save(update_fields=["is_online", "last_seen"])
        token, _ = Token.objects.get_or_create(user=user)
        return Response(
            {
                "token": token.key,
                "user": UserProfileSerializer(user, context={"request": request}).data,
            }
        )


class LogoutView(APIView):
    def post(self, request):
        if request.user.is_authenticated:
            request.user.is_online = False
            request.user.last_seen = timezone.now()
            request.user.save(update_fields=["is_online", "last_seen"])
            Token.objects.filter(user=request.user).delete()
            logout(request)
        return Response({"detail": "Logged out successfully."})


class PasswordResetRequestView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        email = request.data.get("email")
        if not email:
            return Response({"detail": "Email is required."}, status=status.HTTP_400_BAD_REQUEST)
        form = PasswordResetForm({"email": email})
        if form.is_valid():
            form.save(request=request, use_https=request.is_secure())
        return Response(
            {"detail": "If an account with that email exists, a password reset link has been sent."}
        )


class ProfileView(generics.RetrieveUpdateAPIView):
    serializer_class = UserProfileSerializer

    def get_object(self):
        return self.request.user


class UserSearchView(generics.ListAPIView):
    serializer_class = UserPublicSerializer

    def get_queryset(self):
        q = self.request.query_params.get("q", "").strip()
        qs = User.objects.exclude(id=self.request.user.id)
        if q:
            qs = qs.filter(
                Q(username__icontains=q)
                | Q(full_name__icontains=q)
                | Q(email__icontains=q)
            )
        return qs[:30]


class UserDetailView(generics.RetrieveAPIView):
    serializer_class = UserPublicSerializer
    queryset = User.objects.all()


class ChangePasswordView(APIView):
    def post(self, request):
        old_password = request.data.get("old_password")
        new_password = request.data.get("new_password")
        if not old_password or not new_password:
            return Response(
                {"detail": "Both old_password and new_password are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not request.user.check_password(old_password):
            return Response(
                {"detail": "Current password is incorrect."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(new_password) < 6:
            return Response(
                {"detail": "New password must be at least 6 characters."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        request.user.set_password(new_password)
        request.user.must_change_password = False
        request.user.save(update_fields=["password", "must_change_password"])
        return Response({"detail": "Password updated successfully."})


class DeleteAccountView(APIView):
    def delete(self, request):
        password = request.data.get("password")
        if not password or not request.user.check_password(password):
            return Response(
                {"detail": "Valid password is required to delete your account."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        request.user.delete()
        return Response({"detail": "Account deleted."}, status=status.HTTP_200_OK)
