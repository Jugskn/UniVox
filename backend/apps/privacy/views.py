from django.contrib.auth import logout
from drf_spectacular.utils import extend_schema
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.serializers import WithdrawSerializer
from apps.accounts.throttles import IPScopedThrottle
from apps.common.permissions import IsVerifiedUser

from .withdrawal import withdraw_account


class WithdrawView(APIView):
    """Withdraw (delete) your own account. Requires your current password and the literal
    confirmation "WITHDRAW"."""

    permission_classes = [IsVerifiedUser]
    throttle_classes = [IPScopedThrottle]
    throttle_scope = "auth_ip"

    @extend_schema(request=WithdrawSerializer, responses={204: None}, tags=["auth"])
    def post(self, request):
        body = WithdrawSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        if not request.user.check_password(body.validated_data["password"]):
            raise exceptions.ValidationError({"password": ["The password is incorrect."]})
        withdraw_account(request.user, http_request=request)
        logout(request._request)
        return Response(status=status.HTTP_204_NO_CONTENT)
