from rest_framework import serializers
from accounts.serializers import UserPublicSerializer
from .models import CallSession


class CallSessionSerializer(serializers.ModelSerializer):
    caller_detail = UserPublicSerializer(source="caller", read_only=True)
    receiver_detail = UserPublicSerializer(source="receiver", read_only=True)

    class Meta:
        model = CallSession
        fields = [
            "id",
            "caller",
            "caller_detail",
            "receiver",
            "receiver_detail",
            "conversation",
            "call_type",
            "status",
            "started_at",
            "answered_at",
            "ended_at",
            "duration",
            "end_reason",
            "created_at",
        ]
