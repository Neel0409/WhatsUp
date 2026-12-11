from rest_framework import serializers
from accounts.serializers import UserPublicSerializer
from .models import BlockedUser, Contact


class ContactSerializer(serializers.ModelSerializer):
    contact_user_detail = UserPublicSerializer(source="contact_user", read_only=True)

    class Meta:
        model = Contact
        fields = ["id", "contact_user", "contact_user_detail", "nickname", "created_at"]
        read_only_fields = ["id", "created_at"]


class BlockedUserSerializer(serializers.ModelSerializer):
    blocked_detail = UserPublicSerializer(source="blocked", read_only=True)

    class Meta:
        model = BlockedUser
        fields = ["id", "blocked", "blocked_detail", "created_at"]
        read_only_fields = ["id", "created_at"]
