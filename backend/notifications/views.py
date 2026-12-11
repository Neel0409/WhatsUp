from rest_framework import generics
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Notification
from .serializers import NotificationSerializer


class NotificationListView(generics.ListAPIView):
    serializer_class = NotificationSerializer

    def get_queryset(self):
        return Notification.objects.filter(user=self.request.user)


class NotificationMarkReadView(APIView):
    def post(self, request):
        notif_id = request.data.get("id")
        qs = Notification.objects.filter(user=request.user, is_read=False)
        if notif_id:
            qs = qs.filter(id=notif_id)
        qs.update(is_read=True)
        return Response({"detail": "Notifications marked as read."})
