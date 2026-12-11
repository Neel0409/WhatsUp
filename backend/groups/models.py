import uuid
from django.conf import settings
from django.db import models
from core.models import TimeStampedModel


class Group(TimeStampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    conversation = models.OneToOneField(
        "chat.Conversation",
        on_delete=models.CASCADE,
        related_name="group",
    )
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    avatar = models.ImageField(upload_to="group_avatars/", null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="created_groups",
    )
    only_admins_can_send = models.BooleanField(default=False)

    def __str__(self):
        return self.name


class GroupMember(TimeStampedModel):
    ROLE_CHOICES = [
        ("admin", "Admin"),
        ("member", "Member"),
    ]

    group = models.ForeignKey(
        Group,
        on_delete=models.CASCADE,
        related_name="members",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="group_memberships",
    )
    role = models.CharField(max_length=10, choices=ROLE_CHOICES, default="member")

    class Meta:
        unique_together = ("group", "user")
        indexes = [
            models.Index(fields=["group", "user"]),
        ]

    def __str__(self):
        return f"{self.user.username} ({self.role}) in {self.group.name}"
