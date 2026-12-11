import mimetypes
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from contacts.models import BlockedUser, are_users_connected
from .models import (
    Conversation,
    ConversationParticipant,
    Message,
    MessageAttachment,
    MessageDeletion,
    MessageReaction,
    MessageReadReceipt,
)
from .serializers import ConversationSerializer, MessageSerializer

User = get_user_model()

ALLOWED_MIME_PREFIXES = ("image/", "video/", "audio/", "application/pdf", "text/plain")


class ConversationListCreateView(generics.ListCreateAPIView):
    serializer_class = ConversationSerializer

    def get_queryset(self):
        archived = self.request.query_params.get("archived", "false").lower() == "true"
        return (
            Conversation.objects.filter(
                participants__user=self.request.user,
                participants__is_archived=archived,
            )
            .prefetch_related("participants__user", "messages__sender")
            .distinct()
            .order_by("-participants__is_pinned", "-last_message_at", "-created_at")
        )

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        recipient_id = request.data.get("recipient_id")
        if not recipient_id:
            return Response(
                {"detail": "recipient_id is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if str(recipient_id) == str(request.user.id):
            return Response(
                {"detail": "Cannot start a conversation with yourself."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        recipient = get_object_or_404(User, id=recipient_id)
        if BlockedUser.objects.filter(
            Q(blocker=request.user, blocked=recipient)
            | Q(blocker=recipient, blocked=request.user)
        ).exists():
            return Response(
                {"detail": "Messaging is unavailable due to block settings."},
                status=status.HTTP_403_FORBIDDEN,
            )
        if not are_users_connected(request.user, recipient):
            return Response(
                {"detail": "You must have an accepted follow request to message this user."},
                status=status.HTTP_403_FORBIDDEN,
            )

        existing = (
            Conversation.objects.filter(is_group=False, participants__user=request.user)
            .filter(participants__user=recipient)
            .first()
        )
        if existing:
            return Response(
                ConversationSerializer(existing, context={"request": request}).data,
                status=status.HTTP_200_OK,
            )

        conv = Conversation.objects.create(is_group=False, created_by=request.user)
        ConversationParticipant.objects.create(conversation=conv, user=request.user)
        ConversationParticipant.objects.create(conversation=conv, user=recipient)
        return Response(
            ConversationSerializer(conv, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class ConversationSettingsView(APIView):
    def patch(self, request, pk):
        participant = get_object_or_404(
            ConversationParticipant, conversation_id=pk, user=request.user
        )
        for field in ("is_archived", "is_pinned", "is_muted"):
            if field in request.data:
                setattr(participant, field, bool(request.data[field]))
        participant.save()
        return Response(
            {
                "is_archived": participant.is_archived,
                "is_pinned": participant.is_pinned,
                "is_muted": participant.is_muted,
            }
        )


class MessageListCreateView(generics.ListCreateAPIView):
    serializer_class = MessageSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_conversation(self):
        conv = get_object_or_404(Conversation, id=self.kwargs["conversation_id"])
        if not conv.participants.filter(user=self.request.user).exists():
            return None
        return conv

    def get_queryset(self):
        conv = self.get_conversation()
        if conv is None:
            return Message.objects.none()
        qs = (
            conv.messages.exclude(hidden_for__user=self.request.user)
            .select_related("sender", "reply_to__sender")
            .prefetch_related("attachments", "read_receipts", "reactions__user")
            .order_by("created_at")
        )
        q = self.request.query_params.get("q", "").strip()
        if q:
            qs = qs.filter(content__icontains=q, is_deleted=False)
        return qs

    def list(self, request, *args, **kwargs):
        if self.get_conversation() is None:
            return Response({"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN)
        return super().list(request, *args, **kwargs)

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        conv = self.get_conversation()
        if conv is None:
            return Response({"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN)

        content = request.data.get("content", "").strip()
        files = request.FILES.getlist("files")
        if not content and not files:
            return Response(
                {"detail": "Message content or attachment is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        max_bytes = getattr(settings, "MAX_UPLOAD_SIZE_MB", 25) * 1024 * 1024
        for f in files:
            if f.size > max_bytes:
                return Response(
                    {"detail": f"File {f.name} exceeds {settings.MAX_UPLOAD_SIZE_MB}MB limit."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            mime = f.content_type or mimetypes.guess_type(f.name)[0] or ""
            if not any(mime.startswith(p) for p in ALLOWED_MIME_PREFIXES):
                return Response(
                    {"detail": f"Unsupported file type: {mime or f.name}"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        msg_type = request.data.get("message_type", "text")
        if files and msg_type == "text":
            first_mime = files[0].content_type or ""
            if first_mime.startswith("image/"):
                msg_type = "image"
            elif first_mime.startswith("video/"):
                msg_type = "video"
            elif first_mime.startswith("audio/"):
                msg_type = "audio"
            else:
                msg_type = "document"

        reply_to_id = request.data.get("reply_to")
        reply_to = None
        if reply_to_id:
            reply_to = Message.objects.filter(id=reply_to_id, conversation=conv).first()

        msg = Message.objects.create(
            conversation=conv,
            sender=request.user,
            content=content,
            message_type=msg_type,
            reply_to=reply_to,
            client_msg_id=request.data.get("client_msg_id", ""),
        )
        for f in files:
            MessageAttachment.objects.create(
                message=msg,
                file=f,
                file_name=f.name,
                file_size=f.size,
                content_type=f.content_type or "",
            )

        conv.last_message_at = msg.created_at
        conv.save(update_fields=["last_message_at"])

        other_participants = conv.participants.exclude(user=request.user)
        for p in other_participants:
            p.unread_count += 1
            p.save(update_fields=["unread_count"])
            MessageReadReceipt.objects.get_or_create(message=msg, user=p.user)

        return Response(
            MessageSerializer(msg, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class MessageDetailView(APIView):
    def patch(self, request, pk):
        msg = get_object_or_404(Message, id=pk)
        if msg.sender != request.user:
            return Response({"detail": "Only the sender can edit this message."}, status=status.HTTP_403_FORBIDDEN)
        content = request.data.get("content", "").strip()
        if not content:
            return Response({"detail": "Content cannot be empty."}, status=status.HTTP_400_BAD_REQUEST)
        msg.content = content
        msg.is_edited = True
        msg.save(update_fields=["content", "is_edited", "updated_at"])
        return Response(MessageSerializer(msg, context={"request": request}).data)

    def delete(self, request, pk):
        msg = get_object_or_404(Message, id=pk)
        if msg.sender != request.user:
            return Response({"detail": "Only the sender can delete this message."}, status=status.HTTP_403_FORBIDDEN)
        msg.is_deleted = True
        msg.content = ""
        msg.save(update_fields=["is_deleted", "content", "updated_at"])
        return Response({"detail": "Message deleted."})


class MarkConversationReadView(APIView):
    @transaction.atomic
    def post(self, request, conversation_id):
        participant = get_object_or_404(
            ConversationParticipant, conversation_id=conversation_id, user=request.user
        )
        now = timezone.now()
        participant.unread_count = 0
        participant.last_read_at = now
        participant.save(update_fields=["unread_count", "last_read_at"])

        if getattr(request.user, "read_receipts_enabled", True):
            MessageReadReceipt.objects.filter(
                message__conversation_id=conversation_id,
                user=request.user,
                read_at__isnull=True,
            ).update(read_at=now, delivered_at=now)
        else:
            MessageReadReceipt.objects.filter(
                message__conversation_id=conversation_id,
                user=request.user,
                delivered_at__isnull=True,
            ).update(delivered_at=now)

        from notifications.models import Notification
        Notification.objects.filter(
            user=request.user,
            is_read=False,
            data__conversation_id=str(conversation_id),
        ).update(is_read=True)

        if getattr(request.user, "read_receipts_enabled", True):
            from asgiref.sync import async_to_sync
            from channels.layers import get_channel_layer
            channel_layer = get_channel_layer()
            if channel_layer:
                async_to_sync(channel_layer.group_send)(
                    f"chat_{conversation_id}",
                    {
                        "type": "chat.read",
                        "user_id": str(request.user.id),
                        "conversation_id": str(conversation_id),
                    },
                )
        return Response({"detail": "Marked as read.", "unread_count": 0})


class AttachmentDownloadView(APIView):
    def get(self, request, pk):
        attachment = get_object_or_404(MessageAttachment, id=pk)
        if not attachment.message.conversation.participants.filter(user=request.user).exists():
            return Response({"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN)
        return FileResponse(
            attachment.file.open("rb"),
            as_attachment=True,
            filename=attachment.file_name,
        )


class MessageReactionToggleView(APIView):
    def post(self, request, pk):
        msg = get_object_or_404(Message, id=pk)
        if not msg.conversation.participants.filter(user=request.user).exists():
            return Response({"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN)
        emoji = (request.data.get("emoji") or "").strip()
        if not emoji:
            return Response({"detail": "Emoji is required."}, status=status.HTTP_400_BAD_REQUEST)

        existing = MessageReaction.objects.filter(message=msg, user=request.user, emoji=emoji).first()
        if existing:
            existing.delete()
            action = "removed"
        else:
            MessageReaction.objects.create(message=msg, user=request.user, emoji=emoji)
            action = "added"

        reactions = MessageSerializer(msg, context={"request": request}).data["reactions"]

        # Broadcast real-time reaction update
        from asgiref.sync import async_to_sync
        from channels.layers import get_channel_layer
        channel_layer = get_channel_layer()
        if channel_layer:
            async_to_sync(channel_layer.group_send)(
                f"chat_{msg.conversation_id}",
                {
                    "type": "chat.reaction",
                    "message_id": str(msg.id),
                    "reactions": reactions,
                },
            )
        return Response({"action": action, "reactions": reactions})


class MessageDeleteForMeView(APIView):
    def post(self, request, pk):
        msg = get_object_or_404(Message, id=pk)
        if not msg.conversation.participants.filter(user=request.user).exists():
            return Response({"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN)
        MessageDeletion.objects.get_or_create(message=msg, user=request.user)
        return Response({"detail": "Message deleted for you."})


class MessageForwardView(APIView):
    @transaction.atomic
    def post(self, request, pk):
        orig = get_object_or_404(Message, id=pk)
        if not orig.conversation.participants.filter(user=request.user).exists():
            return Response({"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN)
        target_conv_id = request.data.get("conversation_id")
        target_conv = get_object_or_404(Conversation, id=target_conv_id)
        if not target_conv.participants.filter(user=request.user).exists():
            return Response({"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN)

        fwd = Message.objects.create(
            conversation=target_conv,
            sender=request.user,
            content=orig.content,
            message_type=orig.message_type,
        )
        target_conv.last_message_at = fwd.created_at
        target_conv.save(update_fields=["last_message_at"])
        return Response(MessageSerializer(fwd, context={"request": request}).data, status=status.HTTP_201_CREATED)
