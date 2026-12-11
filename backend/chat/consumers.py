import json
from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.db import transaction
from django.utils import timezone

from calls.models import CallSession
from notifications.models import Notification
from .models import Conversation, ConversationParticipant, Message, MessageReadReceipt


class ChatConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.user = self.scope.get("user")
        self.conversation_id = self.scope["url_route"]["kwargs"]["conversation_id"]
        self.room_group_name = f"chat_{self.conversation_id}"

        if not self.user or not self.user.is_authenticated:
            await self.close(code=4001)
            return

        is_member = await self.check_membership(self.conversation_id, self.user.id)
        if not is_member:
            await self.close(code=4003)
            return

        await self.channel_layer.group_add(self.room_group_name, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        if hasattr(self, "room_group_name"):
            await self.channel_layer.group_discard(self.room_group_name, self.channel_name)

    async def receive(self, text_data):
        try:
            data = json.loads(text_data)
        except json.JSONDecodeError:
            return

        event_type = data.get("type")
        if event_type == "message.send":
            content = (data.get("content") or "").strip()
            client_msg_id = data.get("client_msg_id", "")
            reply_to_id = data.get("reply_to")
            if not content:
                return
            msg_payload, participant_ids = await self.save_message(
                self.conversation_id, self.user.id, content, client_msg_id, reply_to_id
            )
            if msg_payload:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {"type": "chat.message", "message": msg_payload},
                )
                for uid in participant_ids:
                    if str(uid) != str(self.user.id):
                        await self.channel_layer.group_send(
                            f"user_{uid}",
                            {
                                "type": "user.notification",
                                "notification": {
                                    "notification_type": "message",
                                    "title": self.user.full_name,
                                    "body": content[:120],
                                    "conversation_id": str(self.conversation_id),
                                },
                            },
                        )

        elif event_type in ("typing.start", "typing.stop"):
            await self.channel_layer.group_send(
                self.room_group_name,
                {
                    "type": "chat.typing",
                    "user_id": str(self.user.id),
                    "username": self.user.username,
                    "is_typing": event_type == "typing.start",
                },
            )

        elif event_type == "message.read":
            sent_receipt = await self.mark_read(self.conversation_id, self.user.id)
            if sent_receipt:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        "type": "chat.read",
                        "user_id": str(self.user.id),
                        "conversation_id": str(self.conversation_id),
                    },
                )

    async def chat_message(self, event):
        await self.send(text_data=json.dumps({"type": "message.new", "message": event["message"]}))

    async def chat_typing(self, event):
        if str(event["user_id"]) != str(self.user.id):
            await self.send(
                text_data=json.dumps(
                    {
                        "type": "typing",
                        "user_id": event["user_id"],
                        "username": event["username"],
                        "is_typing": event["is_typing"],
                    }
                )
            )

    async def chat_read(self, event):
        await self.send(
            text_data=json.dumps(
                {
                    "type": "message.read",
                    "user_id": event["user_id"],
                    "conversation_id": event["conversation_id"],
                }
            )
        )

    async def chat_reaction(self, event):
        await self.send(
            text_data=json.dumps(
                {
                    "type": "message.reaction",
                    "message_id": event["message_id"],
                    "reactions": event["reactions"],
                }
            )
        )

    @database_sync_to_async
    def check_membership(self, conversation_id, user_id):
        return ConversationParticipant.objects.filter(
            conversation_id=conversation_id, user_id=user_id
        ).exists()

    @database_sync_to_async
    def save_message(self, conversation_id, user_id, content, client_msg_id, reply_to_id):
        with transaction.atomic():
            if client_msg_id and Message.objects.filter(
                conversation_id=conversation_id, client_msg_id=client_msg_id
            ).exists():
                return None, []

            conv = Conversation.objects.get(id=conversation_id)
            if not conv.is_group:
                from contacts.models import are_users_connected
                from django.contrib.auth import get_user_model
                User = get_user_model()
                other_p = conv.participants.exclude(user_id=user_id).select_related("user").first()
                sender_u = User.objects.filter(id=user_id).first()
                if not other_p or not sender_u or not are_users_connected(sender_u, other_p.user):
                    return None, []
            reply_to = None
            if reply_to_id:
                reply_to = Message.objects.filter(id=reply_to_id, conversation=conv).first()

            msg = Message.objects.create(
                conversation=conv,
                sender_id=user_id,
                content=content,
                message_type="text",
                reply_to=reply_to,
                client_msg_id=client_msg_id,
            )
            conv.last_message_at = msg.created_at
            conv.save(update_fields=["last_message_at"])

            participants = list(conv.participants.select_related("user"))
            participant_ids = [p.user_id for p in participants]
            for p in participants:
                if p.user_id != user_id:
                    p.unread_count += 1
                    p.save(update_fields=["unread_count"])
                    MessageReadReceipt.objects.get_or_create(message=msg, user=p.user)
                    Notification.objects.create(
                        user=p.user,
                        notification_type="group_message" if conv.is_group else "message",
                        title=msg.sender.full_name,
                        body=content[:120],
                        data={"conversation_id": str(conv.id), "message_id": str(msg.id)},
                    )

            payload = {
                "id": str(msg.id),
                "conversation": str(conv.id),
                "sender": str(msg.sender_id),
                "sender_detail": {
                    "id": str(msg.sender.id),
                    "username": msg.sender.username,
                    "full_name": msg.sender.full_name,
                },
                "content": msg.content,
                "message_type": msg.message_type,
                "reply_to": str(msg.reply_to_id) if msg.reply_to_id else None,
                "client_msg_id": msg.client_msg_id,
                "status": "sent",
                "attachments": [],
                "created_at": msg.created_at.isoformat(),
            }
            return payload, participant_ids

    @database_sync_to_async
    def mark_read(self, conversation_id, user_id):
        from django.contrib.auth import get_user_model
        User = get_user_model()
        user = User.objects.filter(id=user_id).first()
        now = timezone.now()
        ConversationParticipant.objects.filter(
            conversation_id=conversation_id, user_id=user_id
        ).update(unread_count=0, last_read_at=now)
        Notification.objects.filter(
            user_id=user_id,
            is_read=False,
            data__conversation_id=str(conversation_id),
        ).update(is_read=True)

        if user and getattr(user, "read_receipts_enabled", True):
            MessageReadReceipt.objects.filter(
                message__conversation_id=conversation_id,
                user_id=user_id,
                read_at__isnull=True,
            ).update(read_at=now, delivered_at=now)
            return True
        MessageReadReceipt.objects.filter(
            message__conversation_id=conversation_id,
            user_id=user_id,
            delivered_at__isnull=True,
        ).update(delivered_at=now)
        return False


class UserConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.user = self.scope.get("user")
        if not self.user or not self.user.is_authenticated:
            await self.close(code=4001)
            return

        self.user_group = f"user_{self.user.id}"
        await self.channel_layer.group_add(self.user_group, self.channel_name)
        await self.set_online(self.user.id, True)
        await self.accept()

    async def disconnect(self, close_code):
        if hasattr(self, "user") and self.user and self.user.is_authenticated:
            ended_peers = await self.cleanup_user_calls(self.user.id)
            for peer_id, call_id in ended_peers:
                await self.channel_layer.group_send(
                    f"user_{peer_id}",
                    {
                        "type": "webrtc.signal",
                        "payload": {
                            "type": "call_end",
                            "call_id": str(call_id),
                            "reason": "peer_disconnected",
                        },
                    },
                )
            await self.set_online(self.user.id, False)
            await self.channel_layer.group_discard(self.user_group, self.channel_name)

    async def receive(self, text_data):
        try:
            data = json.loads(text_data)
        except json.JSONDecodeError:
            return

        event_type = data.get("type")
        valid_events = {
            "call_initiate",
            "call_ringing",
            "call_accept",
            "call_reject",
            "call_offer",
            "call_answer",
            "ice_candidate",
            "call_end",
            "call_busy",
            "call_unavailable",
            "call_timeout",
            "call_cancel",
        }
        if event_type not in valid_events:
            return

        call_id = data.get("call_id")
        if not call_id:
            return

        peer_id, error = await self.process_call_signal(call_id, self.user.id, event_type)
        if error or not peer_id:
            await self.send(text_data=json.dumps({"type": "call_error", "detail": error or "Unauthorized"}))
            return

        data["from_user_id"] = str(self.user.id)
        data["from_user_name"] = self.user.full_name
        data["from_user_avatar"] = self.user.avatar.url if self.user.avatar else None
        await self.channel_layer.group_send(
            f"user_{peer_id}",
            {"type": "webrtc.signal", "payload": data},
        )

    async def user_notification(self, event):
        await self.send(text_data=json.dumps({"type": "notification.new", "notification": event["notification"]}))

    async def webrtc_signal(self, event):
        await self.send(text_data=json.dumps(event["payload"]))

    @database_sync_to_async
    def process_call_signal(self, call_id, user_id, event_type):
        session = CallSession.objects.select_related("caller", "receiver").filter(id=call_id).first()
        if not session:
            return None, "Call session not found."
        if str(user_id) not in (str(session.caller_id), str(session.receiver_id)):
            return None, "Forbidden: not a participant of this call."

        peer_id = session.receiver_id if str(user_id) == str(session.caller_id) else session.caller_id
        now = timezone.now()

        if event_type == "call_initiate":
            session.status = "ringing"
            session.save(update_fields=["status"])
            Notification.objects.create(
                user=session.receiver,
                notification_type="call",
                title=f"Incoming {session.call_type} call",
                body=f"{session.caller.full_name} is calling you.",
                data={"call_id": str(session.id), "call_type": session.call_type},
            )
        elif event_type == "call_accept":
            session.status = "accepted"
            session.answered_at = now
            session.save(update_fields=["status", "answered_at"])
        elif event_type in ("call_reject", "call_busy", "call_unavailable", "call_timeout", "call_cancel", "call_end"):
            status_map = {
                "call_reject": "rejected",
                "call_busy": "busy",
                "call_unavailable": "missed",
                "call_timeout": "missed",
                "call_cancel": "cancelled",
                "call_end": "ended",
            }
            session.status = status_map[event_type]
            session.ended_at = now
            session.end_reason = event_type
            if session.answered_at:
                session.duration = max(0, int((now - session.answered_at).total_seconds()))
            session.save(update_fields=["status", "ended_at", "end_reason", "duration"])

            if session.status == "missed":
                Notification.objects.create(
                    user=session.receiver,
                    notification_type="missed_call",
                    title="Missed call",
                    body=f"Missed {session.call_type} call from {session.caller.full_name}",
                    data={"call_id": str(session.id), "call_type": session.call_type},
                )
        return str(peer_id), None

    @database_sync_to_async
    def cleanup_user_calls(self, user_id):
        now = timezone.now()
        active = CallSession.objects.filter(
            status__in=("initiated", "ringing", "accepted")
        ).filter(caller_id=user_id) | CallSession.objects.filter(
            status__in=("initiated", "ringing", "accepted")
        ).filter(receiver_id=user_id)
        ended_peers = []
        for s in active:
            peer_id = s.receiver_id if str(s.caller_id) == str(user_id) else s.caller_id
            s.status = "ended"
            s.ended_at = now
            s.end_reason = "disconnected"
            if s.answered_at:
                s.duration = max(0, int((now - s.answered_at).total_seconds()))
            s.save(update_fields=["status", "ended_at", "end_reason", "duration"])
            ended_peers.append((peer_id, s.id))
        return ended_peers

    @database_sync_to_async
    def set_online(self, user_id, online):
        from django.contrib.auth import get_user_model
        User = get_user_model()
        User.objects.filter(id=user_id).update(is_online=online, last_seen=timezone.now())

    async def block_status_changed(self, event):
        await self.send(text_data=json.dumps({
            "type": "block_status_changed",
            "blocked": event.get("blocked"),
            "by_user_id": event.get("by_user_id"),
            "target_user_id": event.get("target_user_id"),
            "message": event.get("message"),
        }))
