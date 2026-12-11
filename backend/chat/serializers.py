from rest_framework import serializers
from accounts.serializers import UserPublicSerializer
from .models import (
    Conversation,
    ConversationParticipant,
    Message,
    MessageAttachment,
    MessageReadReceipt,
)


class MessageAttachmentSerializer(serializers.ModelSerializer):
    file_url = serializers.SerializerMethodField()

    class Meta:
        model = MessageAttachment
        fields = [
            "id",
            "file",
            "file_url",
            "file_name",
            "file_size",
            "content_type",
            "duration_seconds",
            "created_at",
        ]

    def get_file_url(self, obj):
        if not obj.file:
            return None
        request = self.context.get("request")
        if request:
            return request.build_absolute_uri(obj.file.url)
        return obj.file.url


class ReplyPreviewSerializer(serializers.ModelSerializer):
    sender_name = serializers.CharField(source="sender.full_name", read_only=True)

    class Meta:
        model = Message
        fields = ["id", "sender_name", "content", "message_type", "is_deleted"]


class MessageSerializer(serializers.ModelSerializer):
    sender_detail = UserPublicSerializer(source="sender", read_only=True)
    attachments = MessageAttachmentSerializer(many=True, read_only=True)
    reply_to_detail = ReplyPreviewSerializer(source="reply_to", read_only=True)
    status = serializers.SerializerMethodField()
    reactions = serializers.SerializerMethodField()

    class Meta:
        model = Message
        fields = [
            "id",
            "conversation",
            "sender",
            "sender_detail",
            "content",
            "message_type",
            "reply_to",
            "reply_to_detail",
            "is_edited",
            "is_deleted",
            "client_msg_id",
            "attachments",
            "status",
            "reactions",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "sender", "is_edited", "is_deleted", "created_at", "updated_at"]

    def get_status(self, obj):
        receipts = obj.read_receipts.all()
        if any(r.read_at is not None for r in receipts):
            return "read"
        if any(r.delivered_at is not None for r in receipts):
            return "delivered"
        return "sent"

    def get_reactions(self, obj):
        grouped = {}
        for r in obj.reactions.select_related("user").all():
            if r.emoji not in grouped:
                grouped[r.emoji] = {"emoji": r.emoji, "count": 0, "users": [], "user_ids": []}
            grouped[r.emoji]["count"] += 1
            grouped[r.emoji]["users"].append(r.user.full_name or r.user.username)
            grouped[r.emoji]["user_ids"].append(str(r.user_id))
        return list(grouped.values())


class ConversationSerializer(serializers.ModelSerializer):
    other_user = serializers.SerializerMethodField()
    group_info = serializers.SerializerMethodField()
    last_message = serializers.SerializerMethodField()
    participant_settings = serializers.SerializerMethodField()

    class Meta:
        model = Conversation
        fields = [
            "id",
            "is_group",
            "last_message_at",
            "other_user",
            "group_info",
            "last_message",
            "participant_settings",
            "created_at",
        ]

    def get_other_user(self, obj):
        if obj.is_group:
            return None
        request = self.context.get("request")
        if not request:
            return None
        other = (
            obj.participants.exclude(user=request.user)
            .select_related("user")
            .first()
        )
        if not other:
            return None
        return UserPublicSerializer(other.user, context=self.context).data

    def get_group_info(self, obj):
        if not obj.is_group or not hasattr(obj, "group"):
            return None
        g = obj.group
        request = self.context.get("request")
        avatar_url = request.build_absolute_uri(g.avatar.url) if (g.avatar and request) else None
        return {
            "id": str(g.id),
            "name": g.name,
            "description": g.description,
            "avatar_url": avatar_url,
            "member_count": g.members.count(),
        }

    def get_last_message(self, obj):
        msg = obj.messages.select_related("sender").order_by("-created_at").first()
        if not msg:
            return None
        return {
            "id": str(msg.id),
            "content": "This message was deleted" if msg.is_deleted else msg.content,
            "message_type": msg.message_type,
            "sender_id": str(msg.sender_id) if msg.sender_id else None,
            "created_at": msg.created_at.isoformat(),
        }

    def get_participant_settings(self, obj):
        request = self.context.get("request")
        if not request:
            return {}
        p = obj.participants.filter(user=request.user).first()
        if not p:
            return {}
        return {
            "is_archived": p.is_archived,
            "is_pinned": p.is_pinned,
            "is_muted": p.is_muted,
            "unread_count": p.unread_count,
        }
