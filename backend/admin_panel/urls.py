from django.urls import path
from . import views

urlpatterns = [
    path("login/", views.AdminLoginView.as_view(), name="admin-login"),
    path("dashboard/", views.AdminDashboardView.as_view(), name="admin-dashboard"),
    path("users/", views.AdminUsersView.as_view(), name="admin-users"),
    path("users/<uuid:user_id>/action/", views.AdminUserActionView.as_view(), name="admin-user-action"),
    path("groups/", views.AdminGroupsView.as_view(), name="admin-groups"),
    path("groups/<uuid:group_id>/", views.AdminGroupDeleteView.as_view(), name="admin-group-delete"),
    path("report/", views.ReportCreateView.as_view(), name="create-report"),
    path("reports/", views.AdminReportsView.as_view(), name="admin-reports"),
    path("settings/", views.AdminSystemSettingsView.as_view(), name="admin-settings"),
    path("audit-logs/", views.AdminAuditLogsView.as_view(), name="admin-audit-logs"),
]
