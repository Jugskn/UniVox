from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.maintenance.views import MaintenanceTriggerView

api_v1 = [
    path("health/", include("apps.common.urls")),
    path("auth/", include("apps.accounts.urls")),
    path("auth/", include("apps.privacy.urls")),
    path("admin/", include("apps.memberships.admin_urls")),
    path("admin/", include("apps.accounts.admin_urls")),
    path("admin/", include("apps.audit.urls")),
    path("admin/", include("apps.organizations.admin_urls")),
    path("admin/", include("apps.surveys.admin_urls")),
    path("admin/", include("apps.responses.admin_urls")),
    path("", include("apps.organizations.urls")),
    path("", include("apps.surveys.urls")),
    path("", include("apps.responses.urls")),
    path("maintenance/run/", MaintenanceTriggerView.as_view(), name="maintenance-run"),
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("schema/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="schema-docs"),
]

urlpatterns = [path("api/v1/", include(api_v1))]

handler400 = "apps.common.views.bad_request"
handler403 = "apps.common.views.permission_denied"
handler404 = "apps.common.views.not_found"
handler500 = "apps.common.views.server_error"
