import mimetypes
from django.conf import settings
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Status, StatusViewer
from .serializers import StatusSerializer, StatusViewerSerializer

ALLOWED_VIDEO_MIMES = ("video/mp4", "video/webm", "video/ogg", "video/quicktime")
ALLOWED_IMAGE_MIMES = ("image/jpeg", "image/png", "image/gif", "image/webp")


class StatusListCreateView(generics.ListCreateAPIView):
    serializer_class = StatusSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_queryset(self):
        return (
            Status.objects.filter(expires_at__gt=timezone.now())
            .select_related("user")
            .prefetch_related("viewers")
        )

    def create(self, request, *args, **kwargs):
        st_type = request.data.get("status_type", "text")
        media_file = request.FILES.get("media_file")
        if st_type in ("image", "video"):
            if not media_file:
                return Response(
                    {"detail": f"A {st_type} file is required."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            max_bytes = getattr(settings, "MAX_UPLOAD_SIZE_MB", 25) * 1024 * 1024
            if media_file.size > max_bytes:
                return Response(
                    {"detail": f"File exceeds {settings.MAX_UPLOAD_SIZE_MB}MB limit."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            mime = media_file.content_type or mimetypes.guess_type(media_file.name)[0] or ""
            allowed = ALLOWED_VIDEO_MIMES if st_type == "video" else ALLOWED_IMAGE_MIMES
            if mime not in allowed:
                return Response(
                    {"detail": f"Unsupported {st_type} format: {mime or media_file.name}"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class StatusDeleteView(generics.DestroyAPIView):
    def get_queryset(self):
        return Status.objects.filter(user=self.request.user)


class StatusViewRecordView(APIView):
    def post(self, request, pk):
        st = get_object_or_404(Status, id=pk, expires_at__gt=timezone.now())
        if st.user != request.user:
            StatusViewer.objects.get_or_create(status=st, viewer=request.user)
        return Response({"detail": "Status viewed."})


class StatusViewersListView(generics.ListAPIView):
    serializer_class = StatusViewerSerializer

    def get_queryset(self):
        st = get_object_or_404(Status, id=self.kwargs["pk"], user=self.request.user)
        return st.viewers.select_related("viewer")
