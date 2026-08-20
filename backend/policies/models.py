from django.db import models


class PolicyCategory(models.Model):
    """
    Category for policy grouping (e.g. tax_fiscal, banking_capital).
    Primary key is the code string to keep stable references.
    """
    code = models.CharField(max_length=32, primary_key=True)
    label = models.JSONField(
        help_text='i18n labels: {"vi": "...", "en": "...", "cn": "...", "tw": "..."}'
    )
    color = models.CharField(max_length=16)
    text_color = models.CharField(max_length=16)
    sort_order = models.IntegerField(default=0)

    class Meta:
        db_table = 'policy_categories'
        ordering = ['sort_order']
        verbose_name_plural = 'Policy Categories'

    def __str__(self):
        label = self.label
        return label.get('vi', self.code) if isinstance(label, dict) else self.code


class Policy(models.Model):
    """
    A single policy entry with multi-language (vi/en/cn/tw) content.
    ID uses string primary key (p1, p2, ...) for stable URL/bookmarks.
    """
    id = models.CharField(max_length=32, primary_key=True)
    legal_ref = models.CharField(max_length=255)
    category = models.ForeignKey(
        PolicyCategory,
        on_delete=models.PROTECT,
        related_name='policies',
        db_column='category_code',
    )
    effective_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    source_url = models.URLField(max_length=500)
    extra_sources = models.JSONField(
        default=list, blank=True,
        help_text='[{"label": "...", "url": "..."}]'
    )
    impact_sectors = models.JSONField(
        default=list, blank=True,
        help_text='["FDI", "Electronics", ...]'
    )

    # i18n content fields — all {"vi": "...", "en": "...", "cn": "...", "tw": "..."}
    title = models.JSONField()
    one_liner = models.JSONField()
    context = models.JSONField()
    key_provisions = models.JSONField()
    impact = models.JSONField()
    conclusion = models.JSONField()

    # i18n array fields — {"vi": [...], "en": [...], "cn": [...], "tw": [...]}
    affected_groups = models.JSONField(
        default=dict, blank=True,
        help_text='{"vi": ["group1"], "en": ["group1"], ...}'
    )
    opportunity_sectors = models.JSONField(
        default=dict, blank=True,
        help_text='{"vi": ["sector1"], "en": ["sector1"], ...}'
    )

    # Public API only returns published policies. Default True keeps existing rows public.
    # Indexing via composite (is_published, -effective_date) — no separate single-column index.
    is_published = models.BooleanField(
        default=True,
        help_text="If unchecked, policy is hidden from the public policies API (draft).",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'policies'
        ordering = ['-effective_date']
        indexes = [
            models.Index(
                fields=['category', '-effective_date'],
                name='policies_categor_b7e3a4_idx',
            ),
            models.Index(
                fields=['effective_date'],
                name='policies_effecti_3c8d12_idx',
            ),
            models.Index(
                fields=['is_published', '-effective_date'],
                name='policies_is_publ_eff_idx',
            ),
        ]

    def __str__(self):
        title = self.title
        ref = title.get('vi', self.id) if isinstance(title, dict) else self.id
        return f'{self.id} — {ref}'
