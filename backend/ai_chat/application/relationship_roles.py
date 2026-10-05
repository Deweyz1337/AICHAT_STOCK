from __future__ import annotations

import unicodedata
from dataclasses import dataclass


def fold_role_text(value: str) -> str:
    translated = str(value or "").translate({0x0110: "D", 0x0111: "d"})
    return "".join(
        character
        for character in unicodedata.normalize("NFD", translated).casefold()
        if unicodedata.category(character) != "Mn"
    )


@dataclass(frozen=True)
class RelationshipRole:
    role_id: str
    predicates: tuple[str, ...]
    query_aliases: tuple[str, ...]
    evidence_aliases: tuple[str, ...]
    excluded_evidence_aliases: tuple[str, ...] = ()

    def matches_evidence(self, value: str) -> bool:
        folded = fold_role_text(value)
        return (
            any(alias in folded for alias in self.evidence_aliases)
            and not any(alias in folded for alias in self.excluded_evidence_aliases)
        )


# Longest query alias wins. This makes a specific role such as "Phó chủ tịch"
# take precedence over its shorter parent phrase "Chủ tịch".
RELATIONSHIP_ROLES: tuple[RelationshipRole, ...] = (
    RelationshipRole(
        "independent_board_member",
        ("HAS_BOARD_MEMBER",),
        (
            "thanh vien hoi dong quan tri doc lap",
            "thanh vien hdqt doc lap",
            "thanh vien doc lap",
            "independent board member",
            "independent director",
        ),
        ("doc lap", "independent"),
    ),
    RelationshipRole(
        "vice_chairman",
        ("HAS_BOARD_MEMBER",),
        ("pho chu tich hoi dong quan tri", "pho chu tich hdqt", "pho chu tich", "vice chairman", "vice chair"),
        ("pho chu tich", "vice chairman", "vice chair"),
    ),
    RelationshipRole(
        "chairman",
        ("HAS_BOARD_MEMBER",),
        ("chu tich hoi dong quan tri", "chu tich hdqt", "chu tich", "chairman", "chairperson"),
        ("chu tich", "chairman", "chairperson"),
        ("pho chu tich", "vice chairman", "vice chair"),
    ),
    RelationshipRole(
        "deputy_chief_executive",
        ("HAS_EXECUTIVE",),
        ("pho tong giam doc", "pho ceo", "deputy chief executive", "deputy ceo", "deputy general director"),
        ("pho tong giam doc", "pho ceo", "deputy chief executive", "deputy ceo", "deputy general director"),
    ),
    RelationshipRole(
        "chief_executive",
        ("HAS_EXECUTIVE",),
        ("tong giam doc", "chief executive officer", "chief executive", "ceo", "general director"),
        ("tong giam doc", "chief executive officer", "chief executive", "ceo", "general director"),
        ("pho tong giam doc", "pho ceo", "deputy chief executive", "deputy ceo", "deputy general director"),
    ),
    RelationshipRole(
        "chief_accountant",
        ("HAS_CHIEF_ACCOUNTANT",),
        ("ke toan truong", "chief accountant"),
        ("ke toan truong", "chief accountant"),
    ),
)


_ROLE_LOOKUP_SHAPES = (
    "ai la",
    "la ai",
    "nguoi nao",
    "who is",
    "who serves",
    "giu vai tro",
    "giu chuc",
    "dam nhiem",
    "dang la",
)


def resolve_relationship_role(text: str) -> RelationshipRole | None:
    folded = fold_role_text(text)
    try:
        from django.conf import settings

        g2_test_enabled = bool(getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False))
    except Exception:
        g2_test_enabled = False
    matches = (
        (len(alias), role)
        for role in RELATIONSHIP_ROLES
        if role.role_id != "chief_accountant" or g2_test_enabled
        for alias in role.query_aliases
        if alias in folded
    )
    return max(matches, default=(0, None), key=lambda item: item[0])[1]


def is_role_lookup_query(text: str) -> bool:
    folded = fold_role_text(text)
    return resolve_relationship_role(folded) is not None and any(
        shape in folded for shape in _ROLE_LOOKUP_SHAPES
    )
