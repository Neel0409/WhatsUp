from django.contrib.auth import get_user_model
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from chat.models import Conversation, ConversationParticipant
from .models import Group, GroupMember
from .serializers import GroupSerializer

User = get_user_model()


class GroupListCreateView(generics.ListCreateAPIView):
    serializer_class = GroupSerializer

    def get_queryset(self):
        return Group.objects.filter(members__user=self.request.user).prefetch_related(
            "members__user"
        )

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        name = request.data.get("name", "").strip()
        if not name:
            return Response(
                {"detail": "Group name is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        member_ids = request.data.get("member_ids", [])
        if isinstance(member_ids, str):
            member_ids = [m.strip() for m in member_ids.split(",") if m.strip()]

        conv = Conversation.objects.create(is_group=True, created_by=request.user)
        group = Group.objects.create(
            conversation=conv,
            name=name,
            description=request.data.get("description", ""),
            avatar=request.FILES.get("avatar"),
            created_by=request.user,
        )
        GroupMember.objects.create(group=group, user=request.user, role="admin")
        ConversationParticipant.objects.create(conversation=conv, user=request.user)

        for uid in set(member_ids):
            if str(uid) == str(request.user.id):
                continue
            user = User.objects.filter(id=uid).first()
            if user:
                GroupMember.objects.get_or_create(group=group, user=user, defaults={"role": "member"})
                ConversationParticipant.objects.get_or_create(conversation=conv, user=user)

        return Response(
            GroupSerializer(group, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class GroupDetailView(generics.RetrieveUpdateAPIView):
    serializer_class = GroupSerializer

    def get_queryset(self):
        return Group.objects.filter(members__user=self.request.user)

    def update(self, request, *args, **kwargs):
        group = self.get_object()
        if not group.members.filter(user=request.user, role="admin").exists():
            return Response(
                {"detail": "Only group admins can update group info."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().update(request, *args, **kwargs)


class GroupAddMemberView(APIView):
    @transaction.atomic
    def post(self, request, pk):
        group = get_object_or_404(Group, id=pk)
        if not group.members.filter(user=request.user, role="admin").exists():
            return Response({"detail": "Only admins can add members."}, status=status.HTTP_403_FORBIDDEN)
        user_id = request.data.get("user_id")
        target = get_object_or_404(User, id=user_id)
        GroupMember.objects.get_or_create(group=group, user=target, defaults={"role": "member"})
        ConversationParticipant.objects.get_or_create(conversation=group.conversation, user=target)
        return Response(GroupSerializer(group, context={"request": request}).data)


class GroupRemoveMemberView(APIView):
    @transaction.atomic
    def post(self, request, pk):
        group = get_object_or_404(Group, id=pk)
        if not group.members.filter(user=request.user, role="admin").exists():
            return Response({"detail": "Only admins can remove members."}, status=status.HTTP_403_FORBIDDEN)
        user_id = request.data.get("user_id")
        GroupMember.objects.filter(group=group, user_id=user_id).delete()
        ConversationParticipant.objects.filter(conversation=group.conversation, user_id=user_id).delete()
        return Response(GroupSerializer(group, context={"request": request}).data)


class GroupLeaveView(APIView):
    @transaction.atomic
    def post(self, request, pk):
        group = get_object_or_404(Group, id=pk)
        GroupMember.objects.filter(group=group, user=request.user).delete()
        ConversationParticipant.objects.filter(conversation=group.conversation, user=request.user).delete()
        return Response({"detail": "You left the group."})
