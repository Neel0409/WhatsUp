from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path


def health_check(request):
    return JsonResponse({"status": "ok", "service": "nexuschat-api"})


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health/", health_check, name="health-check"),
    path("api/auth/", include("accounts.urls")),
    path("api/contacts/", include("contacts.urls")),
    path("api/chat/", include("chat.urls")),
    path("api/groups/", include("groups.urls")),
    path("api/status/", include("status_app.urls")),
    path("api/notifications/", include("notifications.urls")),
    path("api/calls/", include("calls.urls")),
    path("api/admin-panel/", include("admin_panel.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
