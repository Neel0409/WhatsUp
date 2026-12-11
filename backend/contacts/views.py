from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.contrib.auth import get_user_model
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from notifications.models import Notification

from .models import BlockedUser, Contact
from .serializers import BlockedUserSerializer, ContactSerializer

User = get_user_model()


class ContactListCreateView(generics.ListCreateAPIView):
    serializer_class = ContactSerializer

    def get_queryset(self):
        return Contact.objects.filter(owner=self.request.user).select_related("contact_user")

    def create(self, request, *args, **kwargs):
        contact_user_id = request.data.get("contact_user")
        if str(contact_user_id) == str(request.user.id):
            return Response(
                {"detail": "You cannot add yourself as a contact."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        target = get_object_or_404(User, id=contact_user_id)
        contact, created = Contact.objects.get_or_create(
            owner=request.user,
            contact_user=target,
            defaults={"nickname": request.data.get("nickname", "")},
        )
        serializer = self.get_serializer(contact)
        return Response(
            serializer.data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class ContactDeleteView(generics.DestroyAPIView):
    def get_queryset(self):
        return Contact.objects.filter(owner=self.request.user)


class BlockedUserListView(generics.ListAPIView):
    serializer_class = BlockedUserSerializer

    def get_queryset(self):
        return BlockedUser.objects.filter(blocker=self.request.user).select_related("blocked")


class BlockToggleView(APIView):
    def post(self, request, user_id):
        if str(user_id) == str(request.user.id):
            return Response(
                {"detail": "You cannot block yourself."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        target = get_object_or_404(User, id=user_id)
        obj, created = BlockedUser.objects.get_or_create(
            blocker=request.user, blocked=target
        )
        if not created:
            obj.delete()
            Notification.objects.create(
                user=target,
                notification_type="system",
                title="Contact unblocked",
                body=f"You can now message {request.user.full_name} again.",
                data={"user_id": str(request.user.id), "event": "unblocked"},
            )
            channel_layer = get_channel_layer()
            if channel_layer:
                async_to_sync(channel_layer.group_send)(
                    f"user_{target.id}",
                    {
                        "type": "block_status_changed",
                        "blocked": False,
                        "by_user_id": str(request.user.id),
                        "message": f"You can now message {request.user.full_name} again.",
                    },
                )
                async_to_sync(channel_layer.group_send)(
                    f"user_{request.user.id}",
                    {
                        "type": "block_status_changed",
                        "blocked": False,
                        "target_user_id": str(target.id),
                        "message": "You have unblocked this contact.",
                    },
                )
            return Response({"blocked": False, "detail": "You have unblocked this contact."})

        channel_layer = get_channel_layer()
        if channel_layer:
            async_to_sync(channel_layer.group_send)(
                f"user_{target.id}",
                {
                    "type": "block_status_changed",
                    "blocked": True,
                    "by_user_id": str(request.user.id),
                },
            )
        return Response({"blocked": True, "detail": "User blocked."}, status=status.HTTP_201_CREATED)
