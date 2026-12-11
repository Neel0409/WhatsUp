from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.contrib.auth import get_user_model
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.serializers import UserPublicSerializer
from notifications.models import Notification

from .models import BlockedUser, Contact, FollowRequest
from .serializers import BlockedUserSerializer, ContactSerializer, FollowRequestSerializer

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


def _push_ws_notification(user_id, notification):
    channel_layer = get_channel_layer()
    if channel_layer:
        async_to_sync(channel_layer.group_send)(
            f"user_{user_id}",
            {
                "type": "notification.new",
                "notification": {
                    "id": notification.id,
                    "title": notification.title,
                    "body": notification.body,
                    "notification_type": notification.notification_type,
                    "data": notification.data,
                },
            },
        )


class UsernameSearchView(APIView):
    def get(self, request):
        q = (request.query_params.get("q") or "").strip()
        if not q:
            return Response({"results": []})
        users = (
            User.objects.filter(Q(username__icontains=q) | Q(full_name__icontains=q))
            .exclude(id=request.user.id)
            .order_by("username")[:25]
        )
        blocked_ids = set(
            BlockedUser.objects.filter(blocker=request.user).values_list("blocked_id", flat=True)
        ) | set(
            BlockedUser.objects.filter(blocked=request.user).values_list("blocker_id", flat=True)
        )
        sent_reqs = {
            r.receiver_id: r
            for r in FollowRequest.objects.filter(sender=request.user, receiver__in=users)
        }
        recv_reqs = {
            r.sender_id: r
            for r in FollowRequest.objects.filter(receiver=request.user, sender__in=users)
        }
        results = []
        for u in users:
            data = UserPublicSerializer(u, context={"request": request}).data
            if u.id in blocked_ids:
                follow_status = "blocked"
                req_id = None
            elif (u.id in sent_reqs and sent_reqs[u.id].status == "accepted") or (
                u.id in recv_reqs and recv_reqs[u.id].status == "accepted"
            ):
                follow_status = "accepted"
                req_id = (sent_reqs.get(u.id) or recv_reqs.get(u.id)).id
            elif u.id in sent_reqs and sent_reqs[u.id].status == "pending":
                follow_status = "pending_sent"
                req_id = sent_reqs[u.id].id
            elif u.id in recv_reqs and recv_reqs[u.id].status == "pending":
                follow_status = "pending_received"
                req_id = recv_reqs[u.id].id
            else:
                follow_status = "none"
                req_id = None
            data["follow_status"] = follow_status
            data["request_id"] = req_id
            results.append(data)
        return Response({"results": results})


class FollowRequestListView(APIView):
    def get(self, request):
        incoming = FollowRequest.objects.filter(receiver=request.user, status="pending").select_related("sender", "receiver")
        outgoing = FollowRequest.objects.filter(sender=request.user, status="pending").select_related("sender", "receiver")
        connections = FollowRequest.objects.filter(
            Q(sender=request.user) | Q(receiver=request.user), status="accepted"
        ).select_related("sender", "receiver")
        return Response(
            {
                "incoming": FollowRequestSerializer(incoming, many=True, context={"request": request}).data,
                "outgoing": FollowRequestSerializer(outgoing, many=True, context={"request": request}).data,
                "connections": FollowRequestSerializer(connections, many=True, context={"request": request}).data,
            }
        )


class FollowRequestCreateView(APIView):
    def post(self, request):
        receiver_id = request.data.get("receiver_id")
        if not receiver_id or str(receiver_id) == str(request.user.id):
            return Response({"detail": "Valid receiver_id is required."}, status=status.HTTP_400_BAD_REQUEST)
        receiver = get_object_or_404(User, id=receiver_id)

        if BlockedUser.objects.filter(
            Q(blocker=request.user, blocked=receiver) | Q(blocker=receiver, blocked=request.user)
        ).exists():
            return Response({"detail": "Cannot send follow request to a blocked user."}, status=status.HTTP_403_FORBIDDEN)

        # Check if reverse request is already accepted or pending
        reverse = FollowRequest.objects.filter(sender=receiver, receiver=request.user).first()
        if reverse:
            if reverse.status == "accepted":
                return Response({"detail": "You are already connected."}, status=status.HTTP_400_BAD_REQUEST)
            if reverse.status == "pending":
                return Response({"detail": "This user has already sent you a follow request."}, status=status.HTTP_400_BAD_REQUEST)

        existing = FollowRequest.objects.filter(sender=request.user, receiver=receiver).first()
        if existing:
            if existing.status == "accepted":
                return Response({"detail": "You are already connected."}, status=status.HTTP_400_BAD_REQUEST)
            if existing.status == "pending":
                return Response({"detail": "Follow request already sent."}, status=status.HTTP_400_BAD_REQUEST)
            existing.status = "pending"
            existing.responded_at = None
            existing.save(update_fields=["status", "responded_at", "updated_at"])
            req_obj = existing
        else:
            req_obj = FollowRequest.objects.create(sender=request.user, receiver=receiver, status="pending")

        notif = Notification.objects.create(
            user=receiver,
            notification_type="system",
            title="New Follow Request",
            body=f"{request.user.full_name} (@{request.user.username}) sent you a follow request.",
            data={"request_id": req_obj.id, "sender_id": str(request.user.id), "event": "follow_request"},
        )
        _push_ws_notification(receiver.id, notif)
        return Response(FollowRequestSerializer(req_obj, context={"request": request}).data, status=status.HTTP_201_CREATED)


class FollowRequestActionView(APIView):
    def post(self, request, pk, action):
        if action not in ("accept", "reject", "cancel"):
            return Response({"detail": "Invalid action."}, status=status.HTTP_400_BAD_REQUEST)
        req_obj = get_object_or_404(FollowRequest, id=pk)
        if req_obj.status != "pending":
            return Response({"detail": f"Request is already {req_obj.status}."}, status=status.HTTP_400_BAD_REQUEST)

        if action == "cancel":
            if req_obj.sender_id != request.user.id:
                return Response({"detail": "Only the sender can cancel this request."}, status=status.HTTP_403_FORBIDDEN)
            req_obj.status = "cancelled"
            req_obj.responded_at = timezone.now()
            req_obj.save(update_fields=["status", "responded_at", "updated_at"])
            return Response(FollowRequestSerializer(req_obj, context={"request": request}).data)

        if req_obj.receiver_id != request.user.id:
            return Response({"detail": "Only the recipient can respond to this request."}, status=status.HTTP_403_FORBIDDEN)

        req_obj.status = "accepted" if action == "accept" else "rejected"
        req_obj.responded_at = timezone.now()
        req_obj.save(update_fields=["status", "responded_at", "updated_at"])

        if action == "accept":
            notif = Notification.objects.create(
                user=req_obj.sender,
                notification_type="system",
                title="Follow Request Accepted",
                body=f"{request.user.full_name} (@{request.user.username}) accepted your follow request.",
                data={"request_id": req_obj.id, "user_id": str(request.user.id), "event": "follow_accepted"},
            )
        else:
            notif = Notification.objects.create(
                user=req_obj.sender,
                notification_type="system",
                title="Follow Request Declined",
                body=f"{request.user.full_name} (@{request.user.username}) declined your follow request.",
                data={"request_id": req_obj.id, "user_id": str(request.user.id), "event": "follow_rejected"},
            )
        _push_ws_notification(req_obj.sender_id, notif)
        return Response(FollowRequestSerializer(req_obj, context={"request": request}).data)
