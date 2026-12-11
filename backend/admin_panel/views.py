from datetime import timedelta
from django.contrib.auth import authenticate, get_user_model
from django.db.models import Count
from django.db.models.functions import TruncDate
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.authtoken.models import Token
from rest_framework.response import Response
from rest_framework.views import APIView

from chat.models import Conversation, Message, MessageAttachment
from contacts.models import BlockedUser
from groups.models import Group
from .models import AdminAuditLog, ContentReport, SystemSettings

User = get_user_model()


class IsSuperAdmin(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.is_staff
            and request.user.is_superuser
        )


def log_admin_action(request, action, target_type="", target_id="", details=None):
    AdminAuditLog.objects.create(
        admin_user=request.user if request.user.is_authenticated else None,
        action=action,
        target_type=target_type,
        target_id=str(target_id),
        details=details or {},
        ip_address=request.META.get("REMOTE_ADDR"),
    )


class AdminLoginView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        username = request.data.get("username", "").strip()
        password = request.data.get("password", "")
        user = authenticate(request, username=username, password=password)
        if not user or not (user.is_staff and user.is_superuser):
            return Response(
                {"detail": "Invalid administrator credentials."},
                status=status.HTTP_403_FORBIDDEN,
            )
        token, _ = Token.objects.get_or_create(user=user)
        AdminAuditLog.objects.create(
            admin_user=user,
            action="admin_login",
            ip_address=request.META.get("REMOTE_ADDR"),
        )
        return Response(
            {
                "token": token.key,
                "user": {
                    "id": str(user.id),
                    "username": user.username,
                    "full_name": user.full_name,
                    "must_change_password": user.must_change_password,
                },
            }
        )


class AdminDashboardView(APIView):
    permission_classes = [IsSuperAdmin]

    def get(self, request):
        since = timezone.now() - timedelta(days=7)
        daily_msgs = list(
            Message.objects.filter(created_at__gte=since)
            .annotate(day=TruncDate("created_at"))
            .values("day")
            .annotate(count=Count("id"))
            .order_by("day")
        )
        daily_users = list(
            User.objects.filter(date_joined__gte=since)
            .annotate(day=TruncDate("date_joined"))
            .values("day")
            .annotate(count=Count("id"))
            .order_by("day")
        )
        return Response(
            {
                "stats": {
                    "total_users": User.objects.count(),
                    "active_users": User.objects.filter(is_active=True, is_suspended=False).count(),
                    "online_users": User.objects.filter(is_online=True).count(),
                    "offline_users": User.objects.filter(is_online=False).count(),
                    "total_conversations": Conversation.objects.count(),
                    "total_messages": Message.objects.count(),
                    "total_groups": Group.objects.count(),
                    "total_files": MessageAttachment.objects.count(),
                    "total_reports": ContentReport.objects.filter(status="pending").count(),
                    "blocked_accounts": User.objects.filter(is_suspended=True).count()
                    + BlockedUser.objects.values("blocked").distinct().count(),
                },
                "charts": {
                    "daily_messages": [
                        {"day": str(x["day"]), "count": x["count"]} for x in daily_msgs
                    ],
                    "daily_registrations": [
                        {"day": str(x["day"]), "count": x["count"]} for x in daily_users
                    ],
                },
            }
        )


class AdminUsersView(APIView):
    permission_classes = [IsSuperAdmin]

    def get(self, request):
        q = request.query_params.get("q", "").strip()
        qs = User.objects.all().order_by("-date_joined")
        if q:
            qs = qs.filter(username__icontains=q) | qs.filter(full_name__icontains=q) | qs.filter(email__icontains=q)
        data = [
            {
                "id": str(u.id),
                "username": u.username,
                "full_name": u.full_name,
                "email": u.email,
                "is_online": u.is_online,
                "is_active": u.is_active,
                "is_suspended": u.is_suspended,
                "is_superuser": u.is_superuser,
                "date_joined": u.date_joined.isoformat(),
                "last_seen": u.last_seen.isoformat() if u.last_seen else None,
            }
            for u in qs[:100]
        ]
        return Response({"users": data})


class AdminUserActionView(APIView):
    permission_classes = [IsSuperAdmin]

    def post(self, request, user_id):
        target = get_object_or_404(User, id=user_id)
        action = request.data.get("action")
        if target == request.user and action in ("suspend", "delete"):
            return Response({"detail": "Cannot suspend or delete yourself."}, status=status.HTTP_400_BAD_REQUEST)

        if action == "suspend":
            target.is_suspended = True
            target.save(update_fields=["is_suspended"])
        elif action == "unsuspend":
            target.is_suspended = False
            target.is_active = True
            target.save(update_fields=["is_suspended", "is_active"])
        elif action == "delete":
            target.delete()
            log_admin_action(request, "delete_user", "user", user_id)
            return Response({"detail": "User deleted."})
        else:
            return Response({"detail": "Invalid action."}, status=status.HTTP_400_BAD_REQUEST)

        log_admin_action(request, f"{action}_user", "user", user_id)
        return Response({"detail": f"User {action}ed."})


class AdminGroupsView(APIView):
    permission_classes = [IsSuperAdmin]

    def get(self, request):
        groups = Group.objects.select_related("created_by").prefetch_related("members").all()
        return Response(
            {
                "groups": [
                    {
                        "id": str(g.id),
                        "name": g.name,
                        "description": g.description,
                        "member_count": g.members.count(),
                        "created_by": g.created_by.username if g.created_by else "N/A",
                        "created_at": g.created_at.isoformat(),
                    }
                    for g in groups
                ]
            }
        )


class AdminGroupDeleteView(APIView):
    permission_classes = [IsSuperAdmin]

    def delete(self, request, group_id):
        group = get_object_or_404(Group, id=group_id)
        group.conversation.delete()
        log_admin_action(request, "delete_group", "group", group_id)
        return Response({"detail": "Group deleted."})


class ReportCreateView(APIView):
    def post(self, request):
        target_type = request.data.get("target_type")
        target_id = request.data.get("target_id")
        reason = (request.data.get("reason") or "").strip()
        if target_type not in ("user", "message", "group") or not target_id or not reason:
            return Response({"detail": "Invalid report payload."}, status=status.HTTP_400_BAD_REQUEST)
        report = ContentReport.objects.create(
            reporter=request.user,
            target_type=target_type,
            target_id=str(target_id),
            reason=reason,
        )
        return Response({"id": str(report.id), "detail": "Report submitted."}, status=status.HTTP_201_CREATED)


class AdminReportsView(APIView):
    permission_classes = [IsSuperAdmin]

    def get(self, request):
        reports = ContentReport.objects.select_related("reporter").all()[:100]
        return Response(
            {
                "reports": [
                    {
                        "id": str(r.id),
                        "reporter": r.reporter.username,
                        "target_type": r.target_type,
                        "target_id": r.target_id,
                        "reason": r.reason,
                        "status": r.status,
                        "admin_notes": r.admin_notes,
                        "created_at": r.created_at.isoformat(),
                    }
                    for r in reports
                ]
            }
        )

    def patch(self, request):
        report_id = request.data.get("id")
        report = get_object_or_404(ContentReport, id=report_id)
        if "status" in request.data:
            report.status = request.data["status"]
        if "admin_notes" in request.data:
            report.admin_notes = request.data["admin_notes"]
        report.resolved_by = request.user
        report.save()
        log_admin_action(request, "update_report", "report", report_id, {"status": report.status})
        return Response({"detail": "Report updated."})


class AdminSystemSettingsView(APIView):
    permission_classes = [IsSuperAdmin]

    def get(self, request):
        s = SystemSettings.get_solo()
        return Response(
            {
                "app_name": s.app_name,
                "maintenance_mode": s.maintenance_mode,
                "registration_enabled": s.registration_enabled,
                "max_upload_size_mb": s.max_upload_size_mb,
                "announcement": s.announcement,
            }
        )

    def patch(self, request):
        s = SystemSettings.get_solo()
        for field in ("app_name", "maintenance_mode", "registration_enabled", "max_upload_size_mb", "announcement"):
            if field in request.data:
                setattr(s, field, request.data[field])
        s.save()
        log_admin_action(request, "update_system_settings", "settings", "1")
        return Response({"detail": "System settings updated."})


class AdminAuditLogsView(APIView):
    permission_classes = [IsSuperAdmin]

    def get(self, request):
        logs = AdminAuditLog.objects.select_related("admin_user").all()[:100]
        return Response(
            {
                "logs": [
                    {
                        "id": str(l.id),
                        "admin": l.admin_user.username if l.admin_user else "System",
                        "action": l.action,
                        "target_type": l.target_type,
                        "target_id": l.target_id,
                        "ip_address": l.ip_address,
                        "created_at": l.created_at.isoformat(),
                    }
                    for l in logs
                ]
            }
        )
