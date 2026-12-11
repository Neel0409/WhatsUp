from rest_framework import serializers
from accounts.serializers import UserPublicSerializer
from .models import Group, GroupMember


class GroupMemberSerializer(serializers.ModelSerializer):
    user_detail = UserPublicSerializer(source="user", read_only=True)

    class Meta:
        model = GroupMember
        fields = ["id", "user", "user_detail", "role", "created_at"]


class GroupSerializer(serializers.ModelSerializer):
    members = GroupMemberSerializer(many=True, read_only=True)
    avatar_url = serializers.SerializerMethodField()

    class Meta:
        model = Group
        fields = [
            "id",
            "conversation",
            "name",
            "description",
            "avatar",
            "avatar_url",
            "created_by",
            "only_admins_can_send",
            "members",
            "created_at",
        ]
        read_only_fields = ["id", "conversation", "created_by", "created_at"]

    def get_avatar_url(self, obj):
        if not obj.avatar:
            return None
        request = self.context.get("request")
        if request:
            return request.build_absolute_uri(obj.avatar.url)
        return obj.avatar.url
