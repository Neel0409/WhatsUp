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


class FollowRequest(TimeStampedModel):
    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("accepted", "Accepted"),
        ("rejected", "Rejected"),
        ("cancelled", "Cancelled"),
    ]

    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sent_follow_requests",
    )
    receiver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="received_follow_requests",
    )
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="pending")
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ("sender", "receiver")
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["sender", "status"]),
            models.Index(fields=["receiver", "status"]),
        ]

    def __str__(self):
        return f"{self.sender.username} -> {self.receiver.username} ({self.status})"


def are_users_connected(user_a, user_b):
    """Return True if user_a and user_b have an accepted connection and neither is blocked."""
    if not user_a or not user_b or user_a.id == user_b.id:
        return False
    if BlockedUser.objects.filter(
        models.Q(blocker=user_a, blocked=user_b) | models.Q(blocker=user_b, blocked=user_a)
    ).exists():
        return False
    return FollowRequest.objects.filter(
        (models.Q(sender=user_a, receiver=user_b) | models.Q(sender=user_b, receiver=user_a)),
        status="accepted",
    ).exists()
