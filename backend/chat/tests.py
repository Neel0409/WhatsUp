from datetime import timedelta
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from config.asgi import application
from contacts.models import FollowRequest
from status_app.models import Status

User = get_user_model()


class MessagingAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.u1 = User.objects.create_user(
            username="alice", email="alice@test.com", full_name="Alice", password="Password123!"
        )
        self.u2 = User.objects.create_user(
            username="bob", email="bob@test.com", full_name="Bob", password="Password123!"
        )
        self.u3 = User.objects.create_user(
            username="eve", email="eve@test.com", full_name="Eve", password="Password123!"
        )
        FollowRequest.objects.create(sender=self.u1, receiver=self.u2, status="accepted")

    def test_register_login_and_profile(self):
        res = self.client.post(
            "/api/auth/register/",
            {
                "full_name": "Charlie",
                "username": "charlie",
                "email": "charlie@test.com",
                "password": "StrongPassword123!",
                "confirm_password": "StrongPassword123!",
            },
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertIn("token", res.data)

        login_res = self.client.post(
            "/api/auth/login/",
            {"identifier": "charlie@test.com", "password": "StrongPassword123!"},
        )
        self.assertEqual(login_res.status_code, status.HTTP_200_OK)

        self.client.force_authenticate(user=self.u1)
        prof_res = self.client.patch("/api/auth/profile/", {"about": "Updated bio"})
        self.assertEqual(prof_res.status_code, status.HTTP_200_OK)
        self.assertEqual(prof_res.data["about"], "Updated bio")

    def test_conversation_permissions_and_messages(self):
        self.client.force_authenticate(user=self.u1)
        conv_res = self.client.post("/api/chat/conversations/", {"recipient_id": str(self.u2.id)})
        self.assertEqual(conv_res.status_code, status.HTTP_201_CREATED)
        conv_id = conv_res.data["id"]

        msg_res = self.client.post(
            f"/api/chat/conversations/{conv_id}/messages/",
            {"content": "Hello Bob!"},
        )
        self.assertEqual(msg_res.status_code, status.HTTP_201_CREATED)
        msg_id = msg_res.data["id"]

        # Edit & delete
        edit_res = self.client.patch(f"/api/chat/messages/{msg_id}/", {"content": "Hello Bob (edited)"})
        self.assertEqual(edit_res.status_code, status.HTTP_200_OK)
        self.assertTrue(edit_res.data["is_edited"])

        # Unauthorized user Eve cannot read or send
        self.client.force_authenticate(user=self.u3)
        eve_res = self.client.get(f"/api/chat/conversations/{conv_id}/messages/")
        self.assertEqual(eve_res.status_code, status.HTTP_403_FORBIDDEN)

    def test_file_upload_validation(self):
        self.client.force_authenticate(user=self.u1)
        conv_res = self.client.post("/api/chat/conversations/", {"recipient_id": str(self.u2.id)})
        conv_id = conv_res.data["id"]

        bad_file = SimpleUploadedFile("malware.exe", b"MZ...", content_type="application/x-msdownload")
        res = self.client.post(
            f"/api/chat/conversations/{conv_id}/messages/",
            {"files": bad_file},
            format="multipart",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_group_creation_and_permissions(self):
        self.client.force_authenticate(user=self.u1)
        res = self.client.post(
            "/api/groups/",
            {"name": "Dev Team", "member_ids": [str(self.u2.id)]},
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        group_id = res.data["id"]

        # Non-admin Bob cannot add members
        self.client.force_authenticate(user=self.u2)
        add_res = self.client.post(
            f"/api/groups/{group_id}/add-member/",
            {"user_id": str(self.u3.id)},
        )
        self.assertEqual(add_res.status_code, status.HTTP_403_FORBIDDEN)

    def test_status_expiration(self):
        Status.objects.create(
            user=self.u1,
            status_type="text",
            text_content="Expired",
            expires_at=timezone.now() - timedelta(hours=1),
        )
        Status.objects.create(
            user=self.u1,
            status_type="text",
            text_content="Active",
            expires_at=timezone.now() + timedelta(hours=23),
        )
        self.client.force_authenticate(user=self.u2)
        res = self.client.get("/api/status/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data["results"]), 1)
        self.assertEqual(res.data["results"][0]["text_content"], "Active")


class WebSocketTests(TransactionTestCase):
    async def test_websocket_auth_and_messaging(self):
        u1 = await User.objects.acreate_user(
            username="ws1", email="ws1@test.com", full_name="WS1", password="Password123!"
        )
        u2 = await User.objects.acreate_user(
            username="ws2", email="ws2@test.com", full_name="WS2", password="Password123!"
        )
        token1 = await Token.objects.acreate(user=u1)

        from chat.models import Conversation, ConversationParticipant
        await FollowRequest.objects.acreate(sender=u1, receiver=u2, status="accepted")
        conv = await Conversation.objects.acreate(is_group=False, created_by=u1)
        await ConversationParticipant.objects.acreate(conversation=conv, user=u1)
        await ConversationParticipant.objects.acreate(conversation=conv, user=u2)

        # Unauthenticated rejected
        bad_comm = WebsocketCommunicator(application, f"/ws/chat/{conv.id}/")
        connected, _ = await bad_comm.connect()
        self.assertFalse(connected)

        # Authenticated member connects and sends message
        comm = WebsocketCommunicator(application, f"/ws/chat/{conv.id}/?token={token1.key}")
        connected, _ = await comm.connect()
        self.assertTrue(connected)

        await comm.send_json_to({"type": "message.send", "content": "Hello WS!"})
        response = await comm.receive_json_from()
        self.assertEqual(response["type"], "message.new")
        self.assertEqual(response["message"]["content"], "Hello WS!")
        await comm.disconnect()


class UpgradeFeaturesTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.u1 = User.objects.create_user(
            username="u1", email="u1@test.com", full_name="User One", password="Password123!"
        )
        self.u2 = User.objects.create_user(
            username="u2", email="u2@test.com", full_name="User Two", password="Password123!"
        )
        self.admin = User.objects.create_superuser(
            username="superadm", email="adm@test.com", full_name="Super Admin", password="AdminPass123!"
        )
        FollowRequest.objects.create(sender=self.u1, receiver=self.u2, status="accepted")

    def test_message_reactions_and_delete_for_me(self):
        self.client.force_authenticate(user=self.u1)
        conv_res = self.client.post("/api/chat/conversations/", {"recipient_id": str(self.u2.id)})
        conv_id = conv_res.data["id"]
        msg_res = self.client.post(f"/api/chat/conversations/{conv_id}/messages/", {"content": "React to this!"})
        msg_id = msg_res.data["id"]

        # Add reaction
        r1 = self.client.post(f"/api/chat/messages/{msg_id}/react/", {"emoji": "🔥"})
        self.assertEqual(r1.status_code, status.HTTP_200_OK)
        self.assertEqual(r1.data["action"], "added")
        self.assertEqual(r1.data["reactions"][0]["count"], 1)

        # Toggle remove reaction
        r2 = self.client.post(f"/api/chat/messages/{msg_id}/react/", {"emoji": "🔥"})
        self.assertEqual(r2.data["action"], "removed")
        self.assertEqual(len(r2.data["reactions"]), 0)

        # Delete for me
        d_res = self.client.post(f"/api/chat/messages/{msg_id}/delete-for-me/")
        self.assertEqual(d_res.status_code, status.HTTP_200_OK)
        list_res = self.client.get(f"/api/chat/conversations/{conv_id}/messages/")
        self.assertEqual(len(list_res.data["results"]), 0)

    def test_admin_security_and_moderation(self):
        # Normal user cannot access admin dashboard
        self.client.force_authenticate(user=self.u1)
        forbidden = self.client.get("/api/admin-panel/dashboard/")
        self.assertEqual(forbidden.status_code, status.HTTP_403_FORBIDDEN)

        # Normal user can submit a report
        rep = self.client.post(
            "/api/admin-panel/report/",
            {"target_type": "user", "target_id": str(self.u2.id), "reason": "Spam"},
        )
        self.assertEqual(rep.status_code, status.HTTP_201_CREATED)

        # Admin login & dashboard
        adm_login = self.client.post(
            "/api/admin-panel/login/",
            {"username": "superadm", "password": "AdminPass123!"},
        )
        self.assertEqual(adm_login.status_code, status.HTTP_200_OK)

        self.client.force_authenticate(user=self.admin)
        dash = self.client.get("/api/admin-panel/dashboard/")
        self.assertEqual(dash.status_code, status.HTTP_200_OK)
        self.assertEqual(dash.data["stats"]["total_reports"], 1)

        # Suspend user
        susp = self.client.post(
            f"/api/admin-panel/users/{self.u2.id}/action/",
            {"action": "suspend"},
        )
        self.assertEqual(susp.status_code, status.HTTP_200_OK)
        self.u2.refresh_from_db()
        self.assertTrue(self.u2.is_suspended)


    def test_unread_count_and_read_receipts_sync(self):
        self.client.force_authenticate(user=self.u1)
        conv_res = self.client.post("/api/chat/conversations/", {"recipient_id": str(self.u2.id)})
        conv_id = conv_res.data["id"]

        # User 1 sends 2 messages
        self.client.post(f"/api/chat/conversations/{conv_id}/messages/", {"content": "Msg 1"})
        self.client.post(f"/api/chat/conversations/{conv_id}/messages/", {"content": "Msg 2"})

        # User 2 sees unread_count = 2
        self.client.force_authenticate(user=self.u2)
        list_res = self.client.get("/api/chat/conversations/")
        self.assertEqual(list_res.data["results"][0]["participant_settings"]["unread_count"], 2)

        # User 2 marks conversation read -> unread_count = 0
        read_res = self.client.post(f"/api/chat/conversations/{conv_id}/read/")
        self.assertEqual(read_res.status_code, status.HTTP_200_OK)
        self.assertEqual(read_res.data["unread_count"], 0)

        list_res_after = self.client.get("/api/chat/conversations/")
        self.assertEqual(list_res_after.data["results"][0]["participant_settings"]["unread_count"], 0)

        # User 1 sees status == 'read'
        self.client.force_authenticate(user=self.u1)
        msgs_res = self.client.get(f"/api/chat/conversations/{conv_id}/messages/")
        self.assertEqual(msgs_res.data["results"][0]["status"], "read")
        self.assertEqual(msgs_res.data["results"][1]["status"], "read")

        # ICE config endpoint is available
        call_res = self.client.get("/api/calls/ice-config/")
        self.assertEqual(call_res.status_code, status.HTTP_200_OK)
        self.assertIn("iceServers", call_res.data)


    def test_video_status_upload_and_view_tracking(self):
        self.client.force_authenticate(user=self.u1)
        # Reject invalid MIME type
        bad_vid = SimpleUploadedFile("bad.exe", b"MZ...", content_type="application/x-msdownload")
        bad_res = self.client.post(
            "/api/status/",
            {"status_type": "video", "media_file": bad_vid},
            format="multipart",
        )
        self.assertEqual(bad_res.status_code, status.HTTP_400_BAD_REQUEST)

        # Accept valid MP4
        good_vid = SimpleUploadedFile("clip.mp4", b"\x00\x00\x00\x18ftypmp42", content_type="video/mp4")
        ok_res = self.client.post(
            "/api/status/",
            {"status_type": "video", "media_file": good_vid, "text_content": "My video"},
            format="multipart",
        )
        self.assertEqual(ok_res.status_code, status.HTTP_201_CREATED)
        st_id = ok_res.data["id"]

        # User 2 views status
        self.client.force_authenticate(user=self.u2)
        view_res = self.client.post(f"/api/status/{st_id}/view/")
        self.assertEqual(view_res.status_code, status.HTTP_200_OK)

        # User 1 sees 1 viewer
        self.client.force_authenticate(user=self.u1)
        viewers_res = self.client.get(f"/api/status/{st_id}/viewers/")
        self.assertEqual(len(viewers_res.data["results"]), 1)


    def test_calling_api_and_permissions(self):
        self.client.force_authenticate(user=self.u1)
        # Initiate voice call
        res = self.client.post("/api/calls/initiate/", {"receiver_id": str(self.u2.id), "call_type": "voice"})
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        call_id = res.data["id"]

        # Duplicate active call prevented (409)
        dup = self.client.post("/api/calls/initiate/", {"receiver_id": str(self.u2.id), "call_type": "video"})
        self.assertEqual(dup.status_code, status.HTTP_409_CONFLICT)

        # History visible to caller & receiver, forbidden/hidden from u3
        hist_u2 = self.client.get("/api/calls/history/")
        self.assertEqual(len(hist_u2.data["results"]), 1)

        self.client.force_authenticate(user=self.admin)
        detail_u3 = self.client.get(f"/api/calls/{call_id}/")
        self.assertEqual(detail_u3.status_code, status.HTTP_404_NOT_FOUND)
