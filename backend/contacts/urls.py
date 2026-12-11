from django.urls import path
from . import views

urlpatterns = [
    path("", views.ContactListCreateView.as_view(), name="contact-list"),
    path("<int:pk>/", views.ContactDeleteView.as_view(), name="contact-delete"),
    path("blocked/", views.BlockedUserListView.as_view(), name="blocked-list"),
    path("block/<uuid:user_id>/", views.BlockToggleView.as_view(), name="block-toggle"),
]
