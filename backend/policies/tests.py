from datetime import date

from django.contrib.admin.sites import AdminSite
from django.contrib.auth import get_user_model
from django.contrib.messages.storage.fallback import FallbackStorage
from django.core.management import call_command
from django.test import RequestFactory, TestCase
from rest_framework.test import APIClient

from policies.admin import PolicyAdmin, PolicyAdminForm, validate_i18n_dict
from policies.models import Policy, PolicyCategory

User = get_user_model()


def _admin_request(factory, user, method="post", path="/"):
    request = factory.post(path) if method == "post" else factory.get(path)
    request.user = user
    setattr(request, "session", "session")
    messages = FallbackStorage(request)
    setattr(request, "_messages", messages)
    return request


def _make_category(code="tax"):
    return PolicyCategory.objects.create(
        code=code,
        label={"vi": "Thuế", "en": "Tax", "cn": "税", "tw": "稅"},
        color="#000",
        text_color="#fff",
        sort_order=1,
    )


def _i18n(text="x"):
    return {"vi": text, "en": text, "cn": text, "tw": text}


def _make_policy(pk="p1", published=True, category=None):
    cat = category or _make_category(code=f"cat-{pk}")
    return Policy.objects.create(
        id=pk,
        legal_ref=f"REF/{pk}",
        category=cat,
        effective_date=date(2026, 1, 1),
        source_url="https://example.com/p",
        title=_i18n("title"),
        one_liner=_i18n("one"),
        context=_i18n("ctx"),
        key_provisions=_i18n("key"),
        impact=_i18n("imp"),
        conclusion=_i18n("con"),
        is_published=published,
    )


class PolicyPublicApiPublishedFilterTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        cat = _make_category(code="tax")
        self.pub = _make_policy(pk="pub1", published=True, category=cat)
        self.draft = _make_policy(pk="draft1", published=False, category=cat)

    def test_list_hides_unpublished(self):
        res = self.client.get("/api/v1/policies/")
        self.assertEqual(res.status_code, 200)
        ids = {row["id"] for row in res.data}
        self.assertIn("pub1", ids)
        self.assertNotIn("draft1", ids)

    def test_detail_unpublished_404(self):
        res = self.client.get("/api/v1/policies/draft1/")
        self.assertEqual(res.status_code, 404)

    def test_detail_published_ok(self):
        res = self.client.get("/api/v1/policies/pub1/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["id"], "pub1")


class PolicyAdminI18nAndActionsTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.site = AdminSite()
        self.admin = PolicyAdmin(Policy, self.site)
        self.staff = User.objects.create_superuser(
            email="pol-ops@example.com",
            username="polops",
            password="StrongPass123!",
        )
        self.cat = _make_category(code="bank")
        self.pol = _make_policy(pk="p-edit", published=True, category=self.cat)

    def test_validate_i18n_requires_langs(self):
        errs = validate_i18n_dict({"vi": "a", "en": "b"}, "title")
        self.assertTrue(any("missing" in e for e in errs))

    def test_form_rejects_missing_i18n_keys(self):
        form = PolicyAdminForm(
            data={
                "id": "p-new",
                "legal_ref": "X",
                "category": self.cat.pk,
                "effective_date": "2026-01-01",
                "source_url": "https://example.com",
                "extra_sources": "[]",
                "impact_sectors": "[]",
                "title": '{"vi": "t", "en": "t"}',  # missing cn/tw
                "one_liner": '{"vi": "o", "en": "o", "cn": "o", "tw": "o"}',
                "context": '{"vi": "c", "en": "c", "cn": "c", "tw": "c"}',
                "key_provisions": '{"vi": "k", "en": "k", "cn": "k", "tw": "k"}',
                "impact": '{"vi": "i", "en": "i", "cn": "i", "tw": "i"}',
                "conclusion": '{"vi": "x", "en": "x", "cn": "x", "tw": "x"}',
                "affected_groups": "{}",
                "opportunity_sectors": "{}",
                "is_published": True,
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("title", form.errors)

    def test_publish_unpublish_actions(self):
        request = _admin_request(self.factory, self.staff)
        qs = Policy.objects.filter(pk=self.pol.pk)
        self.admin.unpublish_policies(request, qs)
        self.pol.refresh_from_db()
        self.assertFalse(self.pol.is_published)
        self.admin.publish_policies(request, qs)
        self.pol.refresh_from_db()
        self.assertTrue(self.pol.is_published)

    def test_export_policies_json(self):
        request = _admin_request(self.factory, self.staff)
        response = self.admin.export_policies_json(
            request, Policy.objects.filter(pk=self.pol.pk)
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("application/json", response["Content-Type"])
        body = response.content.decode("utf-8")
        self.assertIn("p-edit", body)
        self.assertIn("categories", body)
        self.assertIn("is_published", body)


class SeedAdminGroupsCommandTests(TestCase):
    def test_seed_admin_groups_idempotent(self):
        from django.contrib.auth.models import Group

        call_command("seed_admin_groups")
        call_command("seed_admin_groups")
        names = set(Group.objects.filter(name__in=["support", "ai_ops", "policy_editor"]).values_list("name", flat=True))
        self.assertEqual(names, {"support", "ai_ops", "policy_editor"})
        policy_editor = Group.objects.get(name="policy_editor")
        self.assertTrue(policy_editor.permissions.filter(codename="change_policy").exists())
        support = Group.objects.get(name="support")
        self.assertTrue(support.permissions.filter(codename="view_user").exists())
        self.assertTrue(support.permissions.filter(codename="view_aimodelentitlement").exists())
        ai_ops = Group.objects.get(name="ai_ops")
        self.assertTrue(ai_ops.permissions.filter(codename="view_analysisrun").exists())

    def test_seed_merge_preserves_extra_permissions(self):
        from django.contrib.auth.models import Group, Permission

        call_command("seed_admin_groups")
        group = Group.objects.get(name="support")
        # Add an unrelated extra perm manually.
        extra = Permission.objects.filter(codename="view_group").first()
        if extra is None:
            # contenttypes auth group perm always exists after auth setup
            extra = Permission.objects.filter(content_type__app_label="auth").first()
        self.assertIsNotNone(extra)
        group.permissions.add(extra)
        call_command("seed_admin_groups")  # merge mode
        group.refresh_from_db()
        self.assertTrue(group.permissions.filter(pk=extra.pk).exists())
        call_command("seed_admin_groups", reset=True)
        group.refresh_from_db()
        self.assertFalse(group.permissions.filter(pk=extra.pk).exists())


class ImportPoliciesPreservePublishedTests(TestCase):
    def test_reimport_without_is_published_preserves_draft(self):
        import json
        import tempfile
        from pathlib import Path

        cat = _make_category(code="imp")
        pol = _make_policy(pk="imp1", published=False, category=cat)
        fixture = {
            "categories": [
                {
                    "code": cat.code,
                    "label": cat.label,
                    "color": cat.color,
                    "text_color": cat.text_color,
                    "sort_order": cat.sort_order,
                }
            ],
            "policies": [
                {
                    "id": pol.id,
                    "legal_ref": "REF-UPDATED",
                    "category_code": cat.code,
                    "effective_date": "2026-01-01",
                    "source_url": "https://example.com/p",
                    "title": _i18n("t"),
                    "one_liner": _i18n("o"),
                    "context": _i18n("c"),
                    "key_provisions": _i18n("k"),
                    "impact": _i18n("i"),
                    "conclusion": _i18n("x"),
                    # deliberately omit is_published
                }
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "policies.json"
            path.write_text(json.dumps(fixture), encoding="utf-8")
            call_command("import_policies", fixture=str(path))
        pol.refresh_from_db()
        self.assertEqual(pol.legal_ref, "REF-UPDATED")
        self.assertFalse(pol.is_published)

    def test_optional_i18n_partial_map_rejected(self):
        errs = validate_i18n_dict(
            {"vi": ["a"]},
            "affected_groups",
            allow_empty=True,
            require_nonempty_values=False,
        )
        self.assertTrue(any("missing" in e for e in errs))
