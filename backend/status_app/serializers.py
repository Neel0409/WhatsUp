from rest_framework import serializers
from accounts.serializers import UserPublicSerializer
from .models import Status, StatusViewer


class StatusViewerSerializer(serializers.ModelSerializer):
    viewer_detail = UserPublicSerializer(source="viewer", read_only=True)

    class Meta:
        model = StatusViewer
        fields = ["id", "viewer", "viewer_detail", "created_at"]


class StatusSerializer(serializers.ModelSerializer):
    user_detail = UserPublicSerializer(source="user", read_only=True)
    media_url = serializers.SerializerMethodField()
    view_count = serializers.SerializerMethodField()

    class Meta:
        model = Status
        fields = [
            "id",
            "user",
            "user_detail",
            "status_type",
            "text_content",
            "background_color",
            "media_file",
            "media_url",
            "privacy",
            "expires_at",
            "view_count",
            "created_at",
        ]
        read_only_fields = ["id", "user", "expires_at", "created_at"]

    def get_media_url(self, obj):
        if not obj.media_file:
            return None
        request = self.context.get("request")
        if request:
            return request.build_absolute_uri(obj.media_file.url)
        return obj.media_file.url

    def get_view_count(self, obj):
        return obj.viewers.count()
