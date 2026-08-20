"""Product-neutral AI risk disclaimer lifecycle.

Both Chatbot and Trading Agents require the same investment-AI notice, but
neither product should import the other's orchestration service to check it.
"""

from __future__ import annotations

from aiagents.constants import DISCLAIMER_VERSION
from aiagents.identity import AiRequestIdentity, tenant_key_for_user
from aiagents.models import AiDisclaimerAcceptance


def _identity_from_user_or_identity(user_or_identity) -> AiRequestIdentity:
    if isinstance(user_or_identity, AiRequestIdentity):
        return user_or_identity
    return AiRequestIdentity(
        user=user_or_identity,
        tenant_key=tenant_key_for_user(user_or_identity),
        is_authenticated=True,
    )


def has_current_disclaimer_acceptance(user_or_identity) -> bool:
    identity = _identity_from_user_or_identity(user_or_identity)
    return AiDisclaimerAcceptance.objects.filter(
        tenant_key=identity.tenant_key,
        version=DISCLAIMER_VERSION,
    ).exists()


def record_disclaimer_acceptance(user_or_identity) -> AiDisclaimerAcceptance:
    identity = _identity_from_user_or_identity(user_or_identity)
    acceptance, _ = AiDisclaimerAcceptance.objects.get_or_create(
        tenant_key=identity.tenant_key,
        version=DISCLAIMER_VERSION,
        defaults={"user": identity.user},
    )
    if identity.user and acceptance.user_id is None:
        acceptance.user = identity.user
        acceptance.save(update_fields=["user"])
    return acceptance

