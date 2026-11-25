"""Authentication endpoints (D-005, D-021).

Enumeration resistance: OTP requests always answer 202 with the same body, whether or not
an account exists, is verified, or a send limit was reached. Verification and login fail
with one generic error.
"""

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.db import IntegrityError, transaction
from django.middleware.csrf import get_token
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from drf_spectacular.utils import extend_schema
from rest_framework import exceptions, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.service import Actions, email_fingerprint, record_event
from apps.common.permissions import IsVerifiedUser
from apps.memberships.eligibility import link_user_to_record

from . import mailer, otp
from .emails import is_institutional_email, normalize_email
from .models import OTPPurpose, User
from .serializers import (
    CsrfSerializer,
    DetailSerializer,
    EmailSerializer,
    LoginSerializer,
    MeSerializer,
    RegisterCompleteSerializer,
    TicketPasswordSerializer,
    TicketResponseSerializer,
    VerifyOTPSerializer,
    validate_new_password,
)
from .throttles import IPScopedThrottle, LoginEmailThrottle

NEUTRAL_OTP_MESSAGE = (
    "If the address can receive a code, one has been sent. Check your institutional inbox."
)
INVALID_CODE = "The code is invalid or has expired."
INVALID_TICKET = "The verification step has expired. Start again."
TAGS = ["auth"]


class InvalidCredentials(exceptions.AuthenticationFailed):
    default_detail = "Invalid email or password."
    default_code = "invalid_credentials"


def _invalid(message: str, code: str):
    return exceptions.ValidationError({"non_field_errors": [message]}, code=code)


class AnonymousAuthView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [IPScopedThrottle]
    throttle_scope = "auth_ip"


@method_decorator(ensure_csrf_cookie, name="dispatch")
class CsrfView(APIView):
    """Issue the CSRF cookie; the SPA echoes it in the X-CSRFToken header."""

    permission_classes = [AllowAny]

    @extend_schema(responses=CsrfSerializer, tags=TAGS)
    def get(self, request):
        return Response({"csrf_token": get_token(request)})


# --- Registration -----------------------------------------------------------------


class RegisterRequestOTPView(AnonymousAuthView):
    @extend_schema(request=EmailSerializer, responses={202: DetailSerializer}, tags=TAGS)
    def post(self, request):
        serializer = EmailSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]

        user = User.objects.filter(email=email).first()
        if user is None:
            try:
                with transaction.atomic():
                    user = User.objects.create_user(email)
            except IntegrityError:
                user = User.objects.get(email=email)

        code = otp.issue_code(email, OTPPurpose.REGISTER)
        if code is not None:
            if user.is_verified:
                mailer.send_existing_account_notice(email)
            else:
                mailer.send_otp_email(email, OTPPurpose.REGISTER, code)
        record_event(
            Actions.REGISTER_OTP_REQUESTED,
            request=request,
            payload={"email_fp": email_fingerprint(email), "sent": code is not None},
        )
        return Response({"detail": NEUTRAL_OTP_MESSAGE}, status=status.HTTP_202_ACCEPTED)


def _verify(request, purpose: str):
    serializer = VerifyOTPSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    email = serializer.validated_data["email"]
    result = otp.verify_code(email, purpose, serializer.validated_data["code"])
    fingerprint = {"email_fp": email_fingerprint(email), "purpose": purpose}
    if result.outcome is otp.VerifyOutcome.OK:
        record_event(Actions.OTP_VERIFIED, request=request, payload=fingerprint)
        return Response(
            {
                "ticket": result.ticket,
                "expires_in_seconds": settings.UNIVOX_OTP["TICKET_TTL_SECONDS"],
            }
        )
    action = (
        Actions.OTP_LOCKED
        if result.outcome is otp.VerifyOutcome.LOCKED
        else Actions.OTP_VERIFY_FAILED
    )
    record_event(action, request=request, payload=fingerprint)
    raise _invalid(INVALID_CODE, "invalid_code")


class RegisterVerifyOTPView(AnonymousAuthView):
    throttle_scope = "otp_verify_ip"

    @extend_schema(request=VerifyOTPSerializer, responses=TicketResponseSerializer, tags=TAGS)
    def post(self, request):
        return _verify(request, OTPPurpose.REGISTER)


class RegisterCompleteView(AnonymousAuthView):
    @extend_schema(request=RegisterCompleteSerializer, responses={201: MeSerializer}, tags=TAGS)
    def post(self, request):
        serializer = RegisterCompleteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        display_name = data.get("display_name", "").strip()

        email = otp.peek_ticket_email(data["ticket"], OTPPurpose.REGISTER)
        if email is None:
            raise _invalid(INVALID_TICKET, "invalid_ticket")
        validate_new_password(data["password"], email=email, display_name=display_name)

        with transaction.atomic():
            email = otp.redeem_ticket(data["ticket"], OTPPurpose.REGISTER)
            user = (
                User.objects.select_for_update()
                .filter(email=email, email_verified_at__isnull=True)
                .first()
                if email
                else None
            )
            if user is None:
                raise _invalid(INVALID_TICKET, "invalid_ticket")
            user.set_password(data["password"])
            user.display_name = display_name
            user.email_verified_at = timezone.now()
            user.is_active = True
            user.save()
            otp.invalidate_all(email, OTPPurpose.REGISTER)
            link_user_to_record(user)
            record_event(Actions.REGISTER_COMPLETED, actor=user, target=user, request=request)
        return Response(MeSerializer(user).data, status=status.HTTP_201_CREATED)


# --- Login / logout ---------------------------------------------------------------


class LoginView(AnonymousAuthView):
    throttle_classes = [IPScopedThrottle, LoginEmailThrottle]
    throttle_scope = "login_ip"

    @extend_schema(request=LoginSerializer, responses=MeSerializer, tags=TAGS)
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = normalize_email(serializer.validated_data["email"])
        user = authenticate(
            request._request, username=email, password=serializer.validated_data["password"]
        )
        # Only an assigned administrator may sign in without an institutional address (D-047).
        # Every other account is institutional by construction; this is defence in depth.
        outside_domain = user is not None and not (
            is_institutional_email(user.email) or user.is_administrator
        )
        if user is None or outside_domain or not user.is_verified or not user.is_active:
            record_event(
                Actions.LOGIN_FAILED,
                request=request,
                payload={"email_fp": email_fingerprint(email)},
            )
            raise InvalidCredentials()
        login(request._request, user)  # rotates the session key and the CSRF token
        record_event(Actions.LOGIN_SUCCEEDED, actor=user, target=user, request=request)
        return Response(MeSerializer(user).data)


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses={204: None}, tags=TAGS)
    def post(self, request):
        user = request.user
        logout(request._request)
        record_event(Actions.LOGOUT, actor=user, target=user, request=request)
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- Password recovery ------------------------------------------------------------


class RecoveryRequestOTPView(AnonymousAuthView):
    @extend_schema(request=EmailSerializer, responses={202: DetailSerializer}, tags=TAGS)
    def post(self, request):
        serializer = EmailSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]
        eligible = User.objects.filter(
            email=email, is_active=True, email_verified_at__isnull=False
        ).exists()
        sent = False
        if eligible:
            code = otp.issue_code(email, OTPPurpose.RECOVER)
            if code is not None:
                mailer.send_otp_email(email, OTPPurpose.RECOVER, code)
                sent = True
        record_event(
            Actions.RECOVERY_OTP_REQUESTED,
            request=request,
            payload={"email_fp": email_fingerprint(email), "sent": sent},
        )
        return Response({"detail": NEUTRAL_OTP_MESSAGE}, status=status.HTTP_202_ACCEPTED)


class RecoveryVerifyOTPView(AnonymousAuthView):
    throttle_scope = "otp_verify_ip"

    @extend_schema(request=VerifyOTPSerializer, responses=TicketResponseSerializer, tags=TAGS)
    def post(self, request):
        return _verify(request, OTPPurpose.RECOVER)


class RecoveryCompleteView(AnonymousAuthView):
    @extend_schema(request=TicketPasswordSerializer, responses={200: DetailSerializer}, tags=TAGS)
    def post(self, request):
        serializer = TicketPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        email = otp.peek_ticket_email(data["ticket"], OTPPurpose.RECOVER)
        if email is None:
            raise _invalid(INVALID_TICKET, "invalid_ticket")
        user = User.objects.filter(email=email).first()
        validate_new_password(
            data["password"], email=email, display_name=user.display_name if user else ""
        )

        with transaction.atomic():
            email = otp.redeem_ticket(data["ticket"], OTPPurpose.RECOVER)
            user = (
                User.objects.select_for_update()
                .filter(email=email, is_active=True, email_verified_at__isnull=False)
                .first()
                if email
                else None
            )
            if user is None:
                raise _invalid(INVALID_TICKET, "invalid_ticket")
            # A new password changes the session auth hash: every existing session ends.
            user.set_password(data["password"])
            user.save(update_fields=["password"])
            otp.invalidate_all(email, OTPPurpose.RECOVER)
            record_event(Actions.RECOVERY_COMPLETED, actor=user, target=user, request=request)
        return Response({"detail": "Your password has been reset. Sign in again."})


# --- Profile ----------------------------------------------------------------------


class MeView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(responses=MeSerializer, tags=TAGS)
    def get(self, request):
        return Response(MeSerializer(request.user).data)

    @extend_schema(request=MeSerializer, responses=MeSerializer, tags=TAGS)
    def patch(self, request):
        serializer = MeSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        changed = "display_name" in serializer.validated_data
        serializer.save()
        if changed:
            record_event(
                Actions.PROFILE_UPDATED,
                actor=request.user,
                target=request.user,
                request=request,
                payload={"fields": ["display_name"]},
            )
        return Response(MeSerializer(request.user).data)
