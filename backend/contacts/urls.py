from django.urls import path
from . import views

urlpatterns = [
    path("", views.ContactListCreateView.as_view(), name="contact-list"),
    path("<int:pk>/", views.ContactDeleteView.as_view(), name="contact-delete"),
    path("blocked/", views.BlockedUserListView.as_view(), name="blocked-list"),
    path("block/<uuid:user_id>/", views.BlockToggleView.as_view(), name="block-toggle"),
    path("search/", views.UsernameSearchView.as_view(), name="username-search"),
    path("follow-requests/", views.FollowRequestListView.as_view(), name="follow-request-list"),
    path("follow-requests/send/", views.FollowRequestCreateView.as_view(), name="follow-request-send"),
    path("follow-requests/<int:pk>/<str:action>/", views.FollowRequestActionView.as_view(), name="follow-request-action"),
]
