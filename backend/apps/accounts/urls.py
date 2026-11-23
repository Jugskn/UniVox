from django.urls import path

from . import views

urlpatterns = [
    path("csrf", views.CsrfView.as_view(), name="auth-csrf"),
    path("register/request-otp", views.RegisterRequestOTPView.as_view(), name="auth-register-otp"),
    path("register/verify-otp", views.RegisterVerifyOTPView.as_view(), name="auth-register-verify"),
    path("register/complete", views.RegisterCompleteView.as_view(), name="auth-register-complete"),
    path("login", views.LoginView.as_view(), name="auth-login"),
    path("logout", views.LogoutView.as_view(), name="auth-logout"),
    path(
        "password-recovery/request-otp",
        views.RecoveryRequestOTPView.as_view(),
        name="auth-recovery-otp",
    ),
    path(
        "password-recovery/verify-otp",
        views.RecoveryVerifyOTPView.as_view(),
        name="auth-recovery-verify",
    ),
    path(
        "password-recovery/complete",
        views.RecoveryCompleteView.as_view(),
        name="auth-recovery-complete",
    ),
    path("me", views.MeView.as_view(), name="auth-me"),
]
