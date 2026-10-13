"""Explicit shared session/JWT authentication for the opt-in Chat bridge."""

from django.contrib.auth import get_user_model


class SharedAuthenticationError(Exception):
    """Sanitized auth failure; never includes the supplied credential."""

    code = "authentication_required"


def shared_user(request):
    """Resolve a verified Bearer identity or the existing authenticated session.

    Any supplied Authorization header is authoritative: malformed, unsupported,
    or invalid credentials fail closed and never fall back to a session cookie.
    """

    raw_header = request.META.get("HTTP_AUTHORIZATION")
    if raw_header is not None:
        parts = raw_header.strip().split()
        if len(parts) != 2 or parts[0].casefold() != "bearer" or not parts[1]:
            raise SharedAuthenticationError()
        try:
            from rest_framework_simplejwt.authentication import JWTAuthentication

            result = JWTAuthentication().authenticate(request)
            user = result[0] if result else None
        except Exception as exc:
            raise SharedAuthenticationError() from exc
    else:
        try:
            user = getattr(request, "user", None)
            if user is not None and not getattr(user, "is_authenticated", False):
                user = None
        except Exception as exc:
            raise SharedAuthenticationError() from exc

    if user is None:
        raise SharedAuthenticationError()
    try:
        model = get_user_model()
        if not isinstance(user, model):
            raise SharedAuthenticationError()
        if getattr(user, "is_authenticated", False) is not True:
            raise SharedAuthenticationError()
        if getattr(user, "is_active", False) is not True:
            raise SharedAuthenticationError()
        if getattr(user, "pk", None) is None:
            raise SharedAuthenticationError()
    except SharedAuthenticationError:
        raise
    except Exception as exc:
        raise SharedAuthenticationError() from exc
    return user
