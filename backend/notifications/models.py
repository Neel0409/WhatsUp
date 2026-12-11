import uuid
from django.conf import settings
from django.db import models
from core.models import TimeStampedModel


class Notification(TimeStampedModel):
    NOTIFICATION_TYPES = [
        ("message", "New Message"),
        ("group_message", "Group Message"),
        ("mention", "Mention"),
        ("call", "Incoming Call"),
        ("missed_call", "Missed Call"),
        ("group_invite", "Group Invite"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    notification_type = models.CharField(max_length=20, choices=NOTIFICATION_TYPES)
    title = models.CharField(max_length=150)
    body = models.TextField(blank=True)
    data = models.JSONField(default=dict, blank=True)
    is_read = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "is_read", "-created_at"]),
        ]

    def __str__(self):
        return f"Notification for {self.user.username}: {self.title}"
