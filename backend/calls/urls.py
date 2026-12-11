from django.urls import path
from . import views

urlpatterns = [
    path("initiate/", views.CallInitiateView.as_view(), name="call-initiate"),
    path("history/", views.CallHistoryView.as_view(), name="call-history"),
    path("ice-config/", views.WebRTCConfigView.as_view(), name="webrtc-ice-config"),
    path("<uuid:pk>/", views.CallDetailView.as_view(), name="call-detail"),
]
