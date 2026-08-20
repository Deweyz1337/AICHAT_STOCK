"""
Seed Django Groups for staff ops roles (idempotent).

Usage:
    python manage.py seed_admin_groups
    python manage.py seed_admin_groups --reset

Groups:
  - support       — limited user/OTP/userdata view-change
  - ai_ops        — aiagents models
  - policy_editor — policies only

By default permissions are **merged** (add-only) so manually added extras are kept.
Use ``--reset`` to replace the group's permission set with the declared list only.

Staff users still need is_staff=True (and optional is_superuser=False).
Assign group via Django Admin → Users → Groups, or shell.

Note: UserAdmin locks is_superuser/is_staff/groups/user_permissions for non-superuser
operators so support change_user cannot privilege-escalate via the form.
"""
from __future__ import annotations

from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.core.management.base import BaseCommand

# (app_label, model, codenames)
# codenames use Django default: add_*, change_*, delete_*, view_*
GROUP_PERMISSIONS: dict[str, list[tuple[str, str, list[str]]]] = {
    "support": [
        ("accounts", "user", ["view_user", "change_user"]),
        ("accounts", "otpcode", ["view_otpcode"]),
        ("accounts", "socialaccount", ["view_socialaccount"]),
        # Read entitlements for grant audit (grant actions use UserAdmin + model perms).
        ("aiagents", "aimodelentitlement", ["view_aimodelentitlement"]),
        ("aiagents", "aimodelprofile", ["view_aimodelprofile"]),
        ("userdata", "watchlist", ["view_watchlist", "change_watchlist"]),
        ("userdata", "viewhistory", ["view_viewhistory"]),
        ("userdata", "savedfilter", ["view_savedfilter", "change_savedfilter"]),
    ],
    "ai_ops": [
        ("aiagents", "aimodelprofile", ["view_aimodelprofile", "change_aimodelprofile"]),
        (
            "aiagents",
            "aimodelentitlement",
            ["view_aimodelentitlement", "add_aimodelentitlement", "change_aimodelentitlement"],
        ),
        ("aiagents", "aientitlementauditevent", ["view_aientitlementauditevent"]),
        (
            "aiagents",
            "analysisrun",
            ["view_analysisrun", "change_analysisrun"],
        ),
        ("aiagents", "analysisresult", ["view_analysisresult"]),
        ("aiagents", "analysisusage", ["view_analysisusage"]),
        ("aiagents", "analysisevent", ["view_analysisevent"]),
        (
            "aiagents",
            "llmmodelprice",
            ["view_llmmodelprice", "add_llmmodelprice", "change_llmmodelprice"],
        ),
        ("aiagents", "analysisdisclaimeracceptance", ["view_analysisdisclaimeracceptance"]),
        ("aiagents", "agentmemoryentry", ["view_agentmemoryentry", "change_agentmemoryentry"]),
        ("aiagents", "chatsession", ["view_chatsession"]),
        ("aiagents", "chatmessage", ["view_chatmessage"]),
        ("aiagents", "chattoolcall", ["view_chattoolcall"]),
        ("aiagents", "chatusage", ["view_chatusage"]),
    ],
    "policy_editor": [
        (
            "policies",
            "policy",
            ["view_policy", "add_policy", "change_policy", "delete_policy"],
        ),
        (
            "policies",
            "policycategory",
            [
                "view_policycategory",
                "add_policycategory",
                "change_policycategory",
                "delete_policycategory",
            ],
        ),
    ],
}


def _resolve_permissions(
    spec: list[tuple[str, str, list[str]]],
) -> tuple[list[Permission], list[str]]:
    perms: list[Permission] = []
    missing: list[str] = []
    for app_label, model, codenames in spec:
        try:
            ct = ContentType.objects.get(app_label=app_label, model=model)
        except ContentType.DoesNotExist:
            missing.append(f"{app_label}.{model} (content type)")
            continue
        for code in codenames:
            try:
                perms.append(Permission.objects.get(content_type=ct, codename=code))
            except Permission.DoesNotExist:
                missing.append(f"{app_label}.{code}")
    return perms, missing


class Command(BaseCommand):
    help = (
        "Create/update staff groups: support, ai_ops, policy_editor. "
        "Default merges permissions (preserves extras). "
        "Use --reset to replace the full set. Users still need is_staff=True."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help=(
                "Replace each group's permissions with the declared set only "
                "(wipes manually added extras). Default is add/merge only."
            ),
        )

    def handle(self, *args, **options):
        reset = bool(options.get("reset"))
        mode = "reset" if reset else "merge"
        self.stdout.write(f"Seeding admin groups (mode={mode})…")

        for group_name, spec in GROUP_PERMISSIONS.items():
            group, created = Group.objects.get_or_create(name=group_name)
            perms, missing = _resolve_permissions(spec)
            if reset:
                group.permissions.set(perms)
            else:
                group.permissions.add(*perms)
            action = "Created" if created else ("Reset" if reset else "Merged")
            self.stdout.write(
                self.style.SUCCESS(
                    f"{action} group '{group_name}' "
                    f"({len(perms)} declared permission(s); "
                    f"total now {group.permissions.count()})."
                )
            )
            if missing:
                self.stdout.write(
                    self.style.WARNING(
                        f"  Missing permissions (skipped): {', '.join(missing)}"
                    )
                )

        self.stdout.write(
            self.style.NOTICE(
                "Note: assign groups to users who already have is_staff=True. "
                "Superusers bypass group permissions. "
                "UserAdmin blocks non-superuser edits to is_superuser/is_staff/groups. "
                "Default seed merges permissions; pass --reset to wipe extras."
            )
        )
