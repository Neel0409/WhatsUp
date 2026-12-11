from django.urls import path
from . import views

urlpatterns = [
    path("", views.GroupListCreateView.as_view(), name="group-list"),
    path("<uuid:pk>/", views.GroupDetailView.as_view(), name="group-detail"),
    path("<uuid:pk>/add-member/", views.GroupAddMemberView.as_view(), name="group-add-member"),
    path("<uuid:pk>/remove-member/", views.GroupRemoveMemberView.as_view(), name="group-remove-member"),
    path("<uuid:pk>/leave/", views.GroupLeaveView.as_view(), name="group-leave"),
]
