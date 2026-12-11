from django.conf import settings
from django.db import models
from core.models import TimeStampedModel


class Contact(TimeStampedModel):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="contacts",
    )
    contact_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="in_contacts_of",
    )
    nickname = models.CharField(max_length=100, blank=True)

    class Meta:
        unique_together = ("owner", "contact_user")
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["owner", "contact_user"]),
        ]

    def __str__(self):
        return f"{self.owner.username} -> {self.contact_user.username}"


class BlockedUser(TimeStampedModel):
    blocker = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="blocked_users",
    )
    blocked = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="blocked_by",
    )

    class Meta:
        unique_together = ("blocker", "blocked")
        indexes = [
            models.Index(fields=["blocker", "blocked"]),
        ]

    def __str__(self):
        return f"{self.blocker.username} blocked {self.blocked.username}"
