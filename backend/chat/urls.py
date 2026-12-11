from django.urls import path
from . import views

urlpatterns = [
    path("conversations/", views.ConversationListCreateView.as_view(), name="conversation-list"),
    path("conversations/<uuid:pk>/settings/", views.ConversationSettingsView.as_view(), name="conversation-settings"),
    path("conversations/<uuid:conversation_id>/messages/", views.MessageListCreateView.as_view(), name="message-list"),
    path("conversations/<uuid:conversation_id>/read/", views.MarkConversationReadView.as_view(), name="conversation-read"),
    path("messages/<uuid:pk>/", views.MessageDetailView.as_view(), name="message-detail"),
    path("messages/<uuid:pk>/react/", views.MessageReactionToggleView.as_view(), name="message-react"),
    path("messages/<uuid:pk>/delete-for-me/", views.MessageDeleteForMeView.as_view(), name="message-delete-for-me"),
    path("messages/<uuid:pk>/forward/", views.MessageForwardView.as_view(), name="message-forward"),
    path("attachments/<uuid:pk>/download/", views.AttachmentDownloadView.as_view(), name="attachment-download"),
]
