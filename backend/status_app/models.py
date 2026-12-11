import uuid
from datetime import timedelta
from django.conf import settings
from django.db import models
from django.utils import timezone
from core.models import TimeStampedModel


def default_status_expiry():
    hours = getattr(settings, "STATUS_EXPIRATION_HOURS", 24)
    return timezone.now() + timedelta(hours=hours)


class Status(TimeStampedModel):
    STATUS_TYPES = [
        ("text", "Text"),
        ("image", "Image"),
        ("video", "Video"),
    ]
    PRIVACY_CHOICES = [
        ("all", "All Contacts"),
        ("public", "Everyone"),
        ("private", "Only Me"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="statuses",
    )
    status_type = models.CharField(max_length=10, choices=STATUS_TYPES, default="text")
    text_content = models.TextField(blank=True)
    background_color = models.CharField(max_length=32, default="#4c1d95")
    media_file = models.FileField(upload_to="statuses/%Y/%m/", null=True, blank=True)
    privacy = models.CharField(max_length=15, choices=PRIVACY_CHOICES, default="all")
    expires_at = models.DateTimeField(default=default_status_expiry, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def is_expired(self):
        return timezone.now() >= self.expires_at

    def __str__(self):
        return f"Status by {self.user.username} ({self.status_type})"


class StatusViewer(TimeStampedModel):
    status = models.ForeignKey(
        Status,
        on_delete=models.CASCADE,
        related_name="viewers",
    )
    viewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="viewed_statuses",
    )

    class Meta:
        unique_together = ("status", "viewer")
        ordering = ["-created_at"]
