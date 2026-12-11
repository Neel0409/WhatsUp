import uuid
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone


class User(AbstractUser):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True, db_index=True)
    full_name = models.CharField(max_length=150)
    avatar = models.ImageField(upload_to="avatars/", null=True, blank=True)
    about = models.CharField(max_length=255, default="Hey there! I am using NexusChat.")
    phone_number = models.CharField(max_length=25, blank=True, default="")
    is_online = models.BooleanField(default=False, db_index=True)
    last_seen = models.DateTimeField(default=timezone.now)
    is_suspended = models.BooleanField(default=False, db_index=True)
    must_change_password = models.BooleanField(default=False)

    # User & Privacy Settings
    theme_preference = models.CharField(
        max_length=10,
        choices=[("dark", "Dark"), ("light", "Light")],
        default="dark",
    )
    chat_wallpaper = models.CharField(max_length=50, default="default")
    font_size = models.CharField(
        max_length=10,
        choices=[("small", "Small"), ("medium", "Medium"), ("large", "Large")],
        default="medium",
    )
    bubble_style = models.CharField(
        max_length=15,
        choices=[("rounded", "Rounded"), ("modern", "Modern"), ("compact", "Compact")],
        default="rounded",
    )
    privacy_last_seen = models.CharField(
        max_length=15,
        choices=[("everyone", "Everyone"), ("contacts", "Contacts"), ("nobody", "Nobody")],
        default="everyone",
    )
    privacy_online_status = models.CharField(
        max_length=15,
        choices=[("everyone", "Everyone"), ("contacts", "Contacts"), ("nobody", "Nobody")],
        default="everyone",
    )
    privacy_profile_photo = models.CharField(
        max_length=15,
        choices=[("everyone", "Everyone"), ("contacts", "Contacts"), ("nobody", "Nobody")],
        default="everyone",
    )
    privacy_about = models.CharField(
        max_length=15,
        choices=[("everyone", "Everyone"), ("contacts", "Contacts"), ("nobody", "Nobody")],
        default="everyone",
    )
    read_receipts_enabled = models.BooleanField(default=True)
    notifications_enabled = models.BooleanField(default=True)
    sound_enabled = models.BooleanField(default=True)

    REQUIRED_FIELDS = ["email", "full_name"]

    class Meta:
        ordering = ["username"]

    def __str__(self):
        return f"{self.full_name} (@{self.username})"
