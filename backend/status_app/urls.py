from django.urls import path
from . import views

urlpatterns = [
    path("", views.StatusListCreateView.as_view(), name="status-list"),
    path("<uuid:pk>/", views.StatusDeleteView.as_view(), name="status-delete"),
    path("<uuid:pk>/view/", views.StatusViewRecordView.as_view(), name="status-view"),
    path("<uuid:pk>/viewers/", views.StatusViewersListView.as_view(), name="status-viewers"),
]
