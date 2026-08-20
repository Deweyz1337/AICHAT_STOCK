import secrets
import os
import base64
import hashlib
import json
import logging
from urllib.parse import urlencode, quote
from urllib.request import Request, urlopen
from datetime import timedelta

import jwt
from jwt import PyJWKClient
from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.core.cache import cache
from django.http import HttpResponseRedirect
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.exceptions import TokenError

from .translations import custom_gettext_lazy as _
from .serializers import RegisterSerializer, LoginSerializer, UserSerializer, ProfileUpdateSerializer
from .models import SocialAccount
from .utils import generate_otp, can_send_otp, verify_otp, send_otp_email

User = get_user_model()

logger = logging.getLogger(__name__)
TEMP_TOKEN_PREFIX = "accounts:temp-token:"
TEMP_TOKEN_TTL_SECONDS = 10 * 60


OIDC_STATE_COOKIE = 'oidc_google_state'
OIDC_NONCE_COOKIE = 'oidc_google_nonce'
OIDC_VERIFIER_COOKIE = 'oidc_google_verifier'


def _store_temp_token(payload: dict, ttl: int = TEMP_TOKEN_TTL_SECONDS) -> str:
    token = secrets.token_urlsafe(32)
    cache.set(f"{TEMP_TOKEN_PREFIX}{token}", payload, ttl)
    return token


def _get_temp_token(token: str) -> dict | None:
    if not token:
        return None
    return cache.get(f"{TEMP_TOKEN_PREFIX}{token}")


def _pop_temp_token(token: str) -> dict | None:
    if not token:
        return None
    key = f"{TEMP_TOKEN_PREFIX}{token}"
    payload = cache.get(key)
    cache.delete(key)
    return payload


def _email_domain(email: str) -> str:
    if "@" not in email:
        return ""
    return email.rsplit("@", 1)[-1].strip().lower()


def _log_otp_delivery_failure(*, email: str, purpose: str, exc: Exception) -> None:
    logger.warning(
        "OTP delivery failed for domain=%s purpose=%s error_type=%s",
        _email_domain(email),
        purpose,
        exc.__class__.__name__,
    )


def _getenv_clean(name: str, default: str = '') -> str:
    value = os.getenv(name, default).strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        value = value[1:-1].strip()
    return value


def _oidc_cookie_secure() -> bool:
    return not settings.DEBUG


def _oidc_cookie_domain() -> str | None:
    """
    Optional cookie domain for OIDC state/nonce/verifier cookies.
    Use this in production when auth may start on one subdomain and callback
    lands on another (for example: www.trading.panvnstock.com -> trading.panvnstock.com).
    """
    domain = _getenv_clean('OIDC_COOKIE_DOMAIN', '')
    return domain or None


def _code_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode('utf-8')).digest()
    return base64.urlsafe_b64encode(digest).decode('utf-8').rstrip('=')


def _new_code_verifier() -> str:
    # PKCE code_verifier: 43-128 chars URL-safe.
    return secrets.token_urlsafe(64)


def _google_oidc_config():
    issuer = _getenv_clean('OIDC_GOOGLE_ISSUER', 'https://accounts.google.com').rstrip('/')
    return {
        'issuer': issuer,
        'client_id': _getenv_clean('OIDC_GOOGLE_CLIENT_ID', ''),
        'client_secret': _getenv_clean('OIDC_GOOGLE_CLIENT_SECRET', ''),
        'redirect_uri': _getenv_clean(
            'OIDC_GOOGLE_REDIRECT_URI',
            'http://localhost:8000/api/v1/auth/oidc/google/callback/',
        ),
        'authorization_endpoint': _getenv_clean(
            'OIDC_GOOGLE_AUTH_ENDPOINT',
            'https://accounts.google.com/o/oauth2/v2/auth',
        ),
        'token_endpoint': _getenv_clean(
            'OIDC_GOOGLE_TOKEN_ENDPOINT',
            'https://oauth2.googleapis.com/token',
        ),
        'jwks_uri': _getenv_clean(
            'OIDC_GOOGLE_JWKS_URI',
            'https://www.googleapis.com/oauth2/v3/certs',
        ),
        'scope': _getenv_clean('OIDC_GOOGLE_SCOPE', 'openid email profile'),
    }


def _oidc_success_redirect_url() -> str:
    return _getenv_clean('OIDC_GOOGLE_SUCCESS_REDIRECT', '/') or '/'


def _oidc_error_redirect_base_url() -> str:
    return _getenv_clean('OIDC_GOOGLE_ERROR_REDIRECT', '/login') or '/login'


def _oidc_error_redirect_url(error_code: str) -> str:
    base = _oidc_error_redirect_base_url()
    separator = '&' if '?' in base else '?'
    return f'{base}{separator}oidc_error={quote(error_code)}'


def _oidc_error_response(error_code: str):
    response = HttpResponseRedirect(_oidc_error_redirect_url(error_code))
    _clear_oidc_cookies(response)
    return response


def _set_oidc_cookies(response, state: str, nonce: str, verifier: str):
    cookie_kwargs = {
        'max_age': 600,
        'httponly': True,
        'secure': _oidc_cookie_secure(),
        'samesite': 'Lax',
        'path': '/',
    }
    cookie_domain = _oidc_cookie_domain()
    if cookie_domain:
        cookie_kwargs['domain'] = cookie_domain

    response.set_cookie(OIDC_STATE_COOKIE, state, **cookie_kwargs)
    response.set_cookie(OIDC_NONCE_COOKIE, nonce, **cookie_kwargs)
    response.set_cookie(OIDC_VERIFIER_COOKIE, verifier, **cookie_kwargs)


def _clear_oidc_cookies(response):
    cookie_kwargs = {'path': '/'}
    cookie_domain = _oidc_cookie_domain()
    if cookie_domain:
        cookie_kwargs['domain'] = cookie_domain

    response.delete_cookie(OIDC_STATE_COOKIE, **cookie_kwargs)
    response.delete_cookie(OIDC_NONCE_COOKIE, **cookie_kwargs)
    response.delete_cookie(OIDC_VERIFIER_COOKIE, **cookie_kwargs)


def _post_form(url: str, payload: dict):
    data = urlencode(payload).encode('utf-8')
    request = Request(url, data=data, method='POST')
    request.add_header('Content-Type', 'application/x-www-form-urlencoded')
    with urlopen(request, timeout=15) as resp:
        raw = resp.read().decode('utf-8')
    return json.loads(raw)


def _unique_username_from_email(email: str) -> str:
    base = (email.split('@')[0] or 'user').strip()[:120] or 'user'
    candidate = base
    suffix = 1
    while User.objects.filter(username__iexact=candidate).exists():
        candidate = f'{base}{suffix}'
        suffix += 1
    return candidate


def _verify_google_id_token(id_token: str, *, config: dict, expected_nonce: str):
    jwks_client = PyJWKClient(config['jwks_uri'])
    signing_key = jwks_client.get_signing_key_from_jwt(id_token)
    claims = jwt.decode(
        id_token,
        signing_key.key,
        algorithms=['RS256'],
        audience=config['client_id'],
        issuer=config['issuer'],
    )
    if expected_nonce and claims.get('nonce') != expected_nonce:
        raise jwt.InvalidTokenError('Invalid nonce')
    return claims


class RegisterView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=RegisterSerializer, responses={201: None})
    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()

        # Auto-send OTP for email verification
        try:
            otp = generate_otp(user, 'email_verify')
            send_otp_email(user.email, otp.code, 'email_verify')
        except Exception as exc:
            _log_otp_delivery_failure(email=user.email, purpose='email_verify', exc=exc)

        return Response(
            {'message': _('Đăng ký thành công.'), 'email': user.email},
            status=status.HTTP_201_CREATED,
        )


class LoginView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=LoginSerializer, responses={200: UserSerializer})
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        login_value = serializer.validated_data['login']
        password = serializer.validated_data['password']

        # Try email first, then username
        if '@' in login_value:
            user = authenticate(request, username=login_value, password=password)
        else:
            try:
                found = User.objects.get(username=login_value)
                user = authenticate(request, username=found.email, password=password)
            except User.DoesNotExist:
                user = None

        if user is None:
            return Response(
                {'detail': _('Email hoặc mật khẩu không chính xác.')},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        # If 2FA is enabled, don't give JWT yet — require OTP
        if user.is_2fa_enabled:
            temp_token = _store_temp_token({
                'user_id': user.id,
                'remember_me': serializer.validated_data.get('remember_me', False),
            })

            # Auto-send OTP
            if can_send_otp(user, 'login_verify'):
                otp = generate_otp(user, 'login_verify')
                try:
                    send_otp_email(user.email, otp.code, 'login_verify')
                except Exception as exc:
                    _log_otp_delivery_failure(email=user.email, purpose='login_verify', exc=exc)

            return Response({
                'requires_2fa': True,
                'temp_token': temp_token,
                'email': user.email,
            })

        # Normal login (no 2FA)
        return self._issue_tokens(user, request, serializer.validated_data.get('remember_me', False))

    @staticmethod
    def _issue_tokens(user, request, remember_me=False):
        refresh = RefreshToken.for_user(user)
        if remember_me:
            refresh.set_exp(lifetime=timedelta(days=30))

        response = Response({
            'access': str(refresh.access_token),
            'user': UserSerializer(user, context={'request': request}).data,
        })

        response.set_cookie(
            key='refresh_token',
            value=str(refresh),
            httponly=True,
            secure=not settings.DEBUG,
            samesite='Lax',
            max_age=30 * 24 * 3600 if remember_me else 24 * 3600,
            path='/api/v1/auth/',
        )
        return response


class RefreshView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=None, responses={200: None})
    def post(self, request):
        raw_token = request.COOKIES.get('refresh_token') or request.data.get('refresh')
        if not raw_token:
            return Response(
                {'detail': _('Không tìm thấy token làm mới.')},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            refresh = RefreshToken(raw_token)
            new_access = str(refresh.access_token)

            # Rotate refresh token
            refresh.blacklist()
            new_refresh = RefreshToken.for_user(
                User.objects.get(id=refresh['user_id'])
            )

            response = Response({'access': new_access})
            response.set_cookie(
                key='refresh_token',
                value=str(new_refresh),
                httponly=True,
                secure=not settings.DEBUG,
                samesite='Lax',
                max_age=24 * 3600,
                path='/api/v1/auth/',
            )
            return response

        except TokenError:
            return Response(
                {'detail': _('Token không hợp lệ hoặc đã hết hạn.')},
                status=status.HTTP_401_UNAUTHORIZED,
            )


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses={200: None})
    def post(self, request):
        raw_token = request.COOKIES.get('refresh_token') or request.data.get('refresh')
        if raw_token:
            try:
                RefreshToken(raw_token).blacklist()
            except TokenError:
                pass

        response = Response({'message': _('Đăng xuất thành công.')})
        response.delete_cookie('refresh_token', path='/api/v1/auth/')
        return response


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: UserSerializer})
    def get(self, request):
        return Response(UserSerializer(request.user, context={'request': request}).data)

    @extend_schema(request=ProfileUpdateSerializer, responses={200: UserSerializer})
    def patch(self, request):
        serializer = ProfileUpdateSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(UserSerializer(request.user, context={'request': request}).data)


class AvatarUploadView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser]

    @extend_schema(request=None, responses={200: UserSerializer})
    def post(self, request):
        avatar_file = request.FILES.get('avatar')
        if not avatar_file:
            return Response({'detail': _('Chưa chọn file.')}, status=status.HTTP_400_BAD_REQUEST)

        allowed_types = ['image/jpeg', 'image/png', 'image/webp', 'image/gif']
        if avatar_file.content_type not in allowed_types:
            return Response({'detail': _('Định dạng file không hợp lệ. Vui lòng dùng JPEG, PNG, WebP, hoặc GIF.')}, status=status.HTTP_400_BAD_REQUEST)

        if avatar_file.size > 5 * 1024 * 1024:
            return Response({'detail': _('File quá lớn. Tối đa 5MB.')}, status=status.HTTP_400_BAD_REQUEST)

        if request.user.avatar:
            request.user.avatar.delete(save=False)

        request.user.avatar = avatar_file
        request.user.save(update_fields=['avatar'])
        return Response(UserSerializer(request.user, context={'request': request}).data)

    @extend_schema(request=None, responses={200: None})
    def delete(self, request):
        if request.user.avatar:
            request.user.avatar.delete(save=False)
            request.user.avatar = None
            request.user.save(update_fields=['avatar'])
        return Response({'message': _('Đã xóa ảnh đại diện.')})


# ============================================
# OTP Views
# ============================================

class SendOTPView(APIView):
    """Send OTP to user's email. Supports both authenticated and unauthenticated flows."""
    permission_classes = [AllowAny]

    def post(self, request):
        purpose = request.data.get('purpose')
        valid_purposes = ['2fa_enable', '2fa_disable', 'login_verify', 'password_reset', 'email_verify', 'password_change']
        if purpose not in valid_purposes:
            return Response({'detail': _('Mục đích không hợp lệ.')}, status=status.HTTP_400_BAD_REQUEST)

        # Determine user
        user = None

        if purpose in ('2fa_enable', '2fa_disable'):
            # Must be authenticated
            if not request.user.is_authenticated:
                return Response({'detail': _('Yêu cầu đăng nhập.')}, status=status.HTTP_401_UNAUTHORIZED)
            user = request.user

        elif purpose == 'login_verify':
            # Use temp_token to find user
            temp_token = request.data.get('temp_token')
            token_data = _get_temp_token(temp_token)
            if not token_data:
                return Response({'detail': _('Phiên làm việc không hợp lệ.')}, status=status.HTTP_400_BAD_REQUEST)
            user = User.objects.filter(id=token_data['user_id']).first()

        elif purpose == 'password_reset':
            # Accept email or username
            login_value = request.data.get('login', '').strip()
            if not login_value:
                return Response({'detail': _('Vui lòng nhập Email hoặc tên đăng nhập.')}, status=status.HTTP_400_BAD_REQUEST)
            if '@' in login_value:
                user = User.objects.filter(email=login_value).first()
            else:
                user = User.objects.filter(username=login_value).first()
            if not user:
                return Response({'detail': _('Không tìm thấy tài khoản với email hoặc tên đăng nhập này.')}, status=status.HTTP_404_NOT_FOUND)

        elif purpose == 'email_verify':
            email = request.data.get('email', '').strip()
            user = User.objects.filter(email=email).first()
            if not user:
                return Response({'detail': _('Không tìm thấy người dùng.')}, status=status.HTTP_400_BAD_REQUEST)

        elif purpose == 'password_change':
            if not request.user.is_authenticated:
                return Response({'detail': _('Yêu cầu đăng nhập.')}, status=status.HTTP_401_UNAUTHORIZED)
            user = request.user

        if not user:
            return Response({'detail': _('Không tìm thấy người dùng.')}, status=status.HTTP_400_BAD_REQUEST)

        # Rate limit
        if not can_send_otp(user, purpose):
            return Response(
                {'detail': _('Vui lòng đợi 60 giây trước khi yêu cầu mã OTP mới.')},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        otp = generate_otp(user, purpose)
        try:
            send_otp_email(user.email, otp.code, purpose)
        except Exception as exc:
            _log_otp_delivery_failure(email=user.email, purpose=purpose, exc=exc)
            return Response({'detail': _('Gửi email thất bại.')}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        return Response({'message': _('Mã OTP đã được gửi thành công.')})


class VerifyOTPView(APIView):
    """Verify OTP and perform the corresponding action."""
    permission_classes = [AllowAny]

    def post(self, request):
        code = request.data.get('code', '').strip()
        purpose = request.data.get('purpose')

        if not code or not purpose:
            return Response({'detail': _('Vui lòng cung cấp mã OTP và mục đích.')}, status=status.HTTP_400_BAD_REQUEST)

        # Determine user
        user = None

        if purpose in ('2fa_enable', '2fa_disable'):
            if not request.user.is_authenticated:
                return Response({'detail': _('Yêu cầu đăng nhập.')}, status=status.HTTP_401_UNAUTHORIZED)
            user = request.user

        elif purpose == 'login_verify':
            temp_token = request.data.get('temp_token')
            token_data = _get_temp_token(temp_token)
            if not token_data:
                return Response({'detail': _('Phiên làm việc không hợp lệ hoặc đã hết hạn.')}, status=status.HTTP_400_BAD_REQUEST)
            user = User.objects.filter(id=token_data['user_id']).first()

        elif purpose == 'password_reset':
            login_value = request.data.get('login', '').strip()
            if '@' in login_value:
                user = User.objects.filter(email=login_value).first()
            else:
                user = User.objects.filter(username=login_value).first()

        elif purpose == 'email_verify':
            email = request.data.get('email', '').strip()
            user = User.objects.filter(email=email).first()

        elif purpose == 'password_change':
            if not request.user.is_authenticated:
                return Response({'detail': _('Yêu cầu đăng nhập.')}, status=status.HTTP_401_UNAUTHORIZED)
            user = request.user

        if not user:
            return Response({'detail': _('Không tìm thấy người dùng.')}, status=status.HTTP_400_BAD_REQUEST)

        # Verify OTP
        success, error = verify_otp(user, code, purpose)
        if not success:
            return Response({'detail': error}, status=status.HTTP_400_BAD_REQUEST)

        # Perform action based on purpose
        if purpose == '2fa_enable':
            user.is_2fa_enabled = True
            user.save(update_fields=['is_2fa_enabled'])
            return Response({
                'message': _('Đã bật xác thực 2 bước (2FA) thành công.'),
                'user': UserSerializer(user, context={'request': request}).data,
            })

        elif purpose == '2fa_disable':
            user.is_2fa_enabled = False
            user.save(update_fields=['is_2fa_enabled'])
            return Response({
                'message': _('Đã tắt xác thực 2 bước (2FA) thành công.'),
                'user': UserSerializer(user, context={'request': request}).data,
            })

        elif purpose == 'login_verify':
            temp_token = request.data.get('temp_token')
            token_data = _pop_temp_token(temp_token) or {}
            remember_me = token_data.get('remember_me', False)
            return LoginView._issue_tokens(user, request, remember_me)

        elif purpose == 'password_reset':
            reset_token = _store_temp_token({'user_id': user.id, 'type': 'password_reset'})
            return Response({
                'message': _('Xác minh OTP thành công.'),
                'reset_token': reset_token,
            })

        elif purpose == 'email_verify':
            if user.email_verified_at is None:
                user.email_verified_at = timezone.now()
                user.save(update_fields=['email_verified_at'])
            return Response({
                'message': _('Xác thực email thành công.'),
                'user': UserSerializer(user, context={'request': request}).data,
            })

        elif purpose == 'password_change':
            reset_token = _store_temp_token({'user_id': user.id, 'type': 'password_reset'})
            return Response({
                'message': _('Xác minh OTP thành công.'),
                'reset_token': reset_token,
            })


class ResetPasswordView(APIView):
    """Reset password using a verified reset token."""
    permission_classes = [AllowAny]

    def post(self, request):
        reset_token = request.data.get('reset_token')
        new_password = request.data.get('new_password')

        if not reset_token or not new_password:
            return Response({'detail': _('Yêu cầu token đặt lại mật khẩu và mật khẩu mới.')}, status=status.HTTP_400_BAD_REQUEST)

        if len(new_password) < 8:
            return Response({'detail': _('Mật khẩu phải có ít nhất 8 ký tự.')}, status=status.HTTP_400_BAD_REQUEST)

        token_data = _pop_temp_token(reset_token)
        if not token_data or token_data.get('type') != 'password_reset':
            return Response({'detail': _('Token đặt lại mật khẩu không hợp lệ hoặc đã hết hạn.')}, status=status.HTTP_400_BAD_REQUEST)

        user = User.objects.filter(id=token_data['user_id']).first()
        if not user:
            return Response({'detail': _('Không tìm thấy người dùng.')}, status=status.HTTP_400_BAD_REQUEST)

        user.set_password(new_password)
        user.save(update_fields=['password'])
        return Response({'message': _('Đặt lại mật khẩu thành công.')})

class OIDCGoogleStartView(APIView):
    """
    OIDC Google start endpoint.
    - Creates state/nonce + PKCE verifier
    - Stores them in short-lived HttpOnly cookies
    - Redirects user to Google authorize URL
    """

    permission_classes = [AllowAny]

    def get(self, request):
        config = _google_oidc_config()
        if not config['client_id']:
            return _oidc_error_response('missing_client_id')

        state = secrets.token_urlsafe(32)
        nonce = secrets.token_urlsafe(32)
        verifier = _new_code_verifier()
        challenge = _code_challenge(verifier)

        authorize_params = {
            'client_id': config['client_id'],
            'redirect_uri': config['redirect_uri'],
            'response_type': 'code',
            'scope': config['scope'],
            'state': state,
            'nonce': nonce,
            'code_challenge': challenge,
            'code_challenge_method': 'S256',
            'access_type': 'offline',
            'prompt': 'consent',
        }
        authorize_url = f"{config['authorization_endpoint']}?{urlencode(authorize_params)}"

        response = HttpResponseRedirect(authorize_url)

        _set_oidc_cookies(response, state=state, nonce=nonce, verifier=verifier)
        return response


class OIDCGoogleCallbackView(APIView):
    """
    OIDC Google callback skeleton:
    - Validates state + nonce + PKCE
    - Exchanges code for tokens
    - Verifies id_token signature/claims
    - Links/creates local user + social account
    - Issues local JWT using existing login flow
    """

    permission_classes = [AllowAny]

    def get(self, request):
        error = request.query_params.get('error')
        if error:
            return _oidc_error_response(f'provider_{error}')

        code = request.query_params.get('code')
        state = request.query_params.get('state')
        expected_state = request.COOKIES.get(OIDC_STATE_COOKIE)
        expected_nonce = request.COOKIES.get(OIDC_NONCE_COOKIE, '')
        verifier = request.COOKIES.get(OIDC_VERIFIER_COOKIE, '')

        if not code or not state:
            return _oidc_error_response('missing_code_state')

        if not expected_state or state != expected_state:
            return _oidc_error_response('invalid_state')

        if not verifier:
            return _oidc_error_response('missing_verifier')

        config = _google_oidc_config()
        if not config['client_id'] or not config['client_secret']:
            return _oidc_error_response('missing_client_credentials')

        try:
            token_data = _post_form(
                config['token_endpoint'],
                {
                    'grant_type': 'authorization_code',
                    'code': code,
                    'client_id': config['client_id'],
                    'client_secret': config['client_secret'],
                    'redirect_uri': config['redirect_uri'],
                    'code_verifier': verifier,
                },
            )
        except Exception:
            return _oidc_error_response('token_exchange_failed')

        id_token = token_data.get('id_token')
        if not id_token:
            return _oidc_error_response('missing_id_token')

        try:
            claims = _verify_google_id_token(
                id_token,
                config=config,
                expected_nonce=expected_nonce,
            )
        except Exception:
            return _oidc_error_response('invalid_id_token')

        provider_user_id = str(claims.get('sub') or '').strip()
        email = (claims.get('email') or '').strip().lower()
        if not provider_user_id:
            return _oidc_error_response('missing_subject')
        if not email:
            return _oidc_error_response('missing_email')

        social = SocialAccount.objects.select_related('user').filter(
            provider='google',
            provider_user_id=provider_user_id,
        ).first()

        if social:
            user = social.user
        else:
            user = User.objects.filter(email__iexact=email).first()
            if not user:
                username = _unique_username_from_email(email)
                user = User.objects.create_user(
                    email=email,
                    username=username,
                    password=secrets.token_urlsafe(32),
                )
                first_name = (claims.get('given_name') or '').strip()
                last_name = (claims.get('family_name') or '').strip()
                updates = []
                if first_name:
                    user.first_name = first_name
                    updates.append('first_name')
                if last_name:
                    user.last_name = last_name
                    updates.append('last_name')
                if updates:
                    user.save(update_fields=updates)

            SocialAccount.objects.update_or_create(
                provider='google',
                provider_user_id=provider_user_id,
                defaults={
                    'user': user,
                    'email': email,
                    'raw_profile': claims,
                },
            )

        # Reuse existing local JWT issuing flow
        response = LoginView._issue_tokens(user, request, remember_me=False)
        _clear_oidc_cookies(response)
        response.status_code = status.HTTP_302_FOUND
        response['Location'] = _oidc_success_redirect_url()
        response.data = None

        return response
