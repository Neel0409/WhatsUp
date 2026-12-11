from django.conf import settings
from django.contrib.auth import get_user_model
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from contacts.models import BlockedUser
from .models import CallSession
from .serializers import CallSessionSerializer

User = get_user_model()
ACTIVE_CALL_STATUSES = ("initiated", "ringing", "accepted")


class CallInitiateView(APIView):
    def post(self, request):
        receiver_id = request.data.get("receiver_id")
        call_type = request.data.get("call_type", "voice")
        conversation_id = request.data.get("conversation_id")

        if call_type not in ("voice", "video"):
            return Response({"detail": "Invalid call_type."}, status=status.HTTP_400_BAD_REQUEST)
        if not receiver_id or str(receiver_id) == str(request.user.id):
            return Response({"detail": "Valid receiver_id is required."}, status=status.HTTP_400_BAD_REQUEST)

        receiver = get_object_or_404(User, id=receiver_id)
        if BlockedUser.objects.filter(blocker=request.user, blocked=receiver).exists():
            return Response(
                {"detail": "You have blocked this user. Unblock them to place a call."},
                status=status.HTTP_403_FORBIDDEN,
            )
        if BlockedUser.objects.filter(blocker=receiver, blocked=request.user).exists():
            return Response({"detail": "Call blocked."}, status=status.HTTP_403_FORBIDDEN)

        # Prevent duplicate active calls
        if CallSession.objects.filter(
            Q(caller=request.user) | Q(receiver=request.user),
            status__in=ACTIVE_CALL_STATUSES,
        ).exists():
            return Response({"detail": "You already have an active call."}, status=status.HTTP_409_CONFLICT)

        if CallSession.objects.filter(
            Q(caller=receiver) | Q(receiver=receiver),
            status__in=ACTIVE_CALL_STATUSES,
        ).exists():
            return Response({"detail": "Recipient is busy on another call.", "busy": True}, status=status.HTTP_409_CONFLICT)

        session = CallSession.objects.create(
            caller=request.user,
            receiver=receiver,
            conversation_id=conversation_id,
            call_type=call_type,
            status="initiated",
            started_at=timezone.now(),
        )
        return Response(CallSessionSerializer(session, context={"request": request}).data, status=status.HTTP_201_CREATED)


class CallHistoryView(generics.ListAPIView):
    serializer_class = CallSessionSerializer

    def get_queryset(self):
        return CallSession.objects.filter(
            Q(caller=self.request.user) | Q(receiver=self.request.user)
        ).select_related("caller", "receiver")


class CallDetailView(generics.RetrieveAPIView):
    serializer_class = CallSessionSerializer

    def get_queryset(self):
        return CallSession.objects.filter(
            Q(caller=self.request.user) | Q(receiver=self.request.user)
        ).select_related("caller", "receiver")


class WebRTCConfigView(APIView):
    def get(self, request):
        stun_urls = [u.strip() for u in getattr(settings, "WEBRTC_STUN_URL", "stun:stun.l.google.com:19302").split(",") if u.strip()]
        ice_servers = [{"urls": u} for u in stun_urls]
        turn_url = getattr(settings, "WEBRTC_TURN_URL", "")
        if turn_url:
            turn_entry = {"urls": turn_url}
            if getattr(settings, "WEBRTC_TURN_USERNAME", ""):
                turn_entry["username"] = settings.WEBRTC_TURN_USERNAME
            if getattr(settings, "WEBRTC_TURN_CREDENTIAL", ""):
                turn_entry["credential"] = settings.WEBRTC_TURN_CREDENTIAL
            ice_servers.append(turn_entry)
        return Response(
            {
                "iceServers": ice_servers,
                "turnConfigured": bool(turn_url),
            }
        )
