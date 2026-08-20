from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from companies.models import Company


# ============================================================================
# NORMALIZED SQL SCHEMA FOR FINANCIAL STATEMENTS
# ============================================================================

class FinancialReport(models.Model):
    """
    Report header - one per company per period
    Contains metadata and raw JSON backup
    """
    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name='financial_reports'
    )
    
    # Report Type (5 types)
    REPORT_TYPE_CHOICES = [
        ('CSTC', 'Chỉ số tài chính'),
        ('CDKT', 'Cân đối kế toán'),
        ('KQKD', 'Kết quả kinh doanh'),
        ('LCTT', 'Lưu chuyển tiền tệ'),
        ('CTKH', 'Chỉ tiêu kế hoạch'),
    ]
    report_type = models.CharField(
        max_length=10,
        choices=REPORT_TYPE_CHOICES,
        help_text='Type of financial report'
    )
    
    business_type = models.IntegerField(
        help_text='1=General, 2=Securities, 3=Bank, 5=Insurance (NOT 4!)'
    )
    
    # Period information
    year = models.IntegerField()
    period = models.CharField(
        max_length=10,
        help_text='Q1, Q2, Q3, Q4'
    )
    term_type = models.IntegerField(
        null=True,
        blank=True,
        help_text='1=yearly, 2=quarterly'
    )
    
    # Report type
    united = models.CharField(
        max_length=10,
        null=True,
        blank=True,
        help_text='HN=Consolidated, ĐL=Stand-alone, CTM=Parent Company'
    )
    audited_status = models.CharField(
        max_length=20,
        null=True,
        blank=True,
        help_text='KT=Audited, SX=Reviewed, CKT=Unaudited'
    )
    
    # Period dates
    period_begin = models.CharField(max_length=10, null=True, blank=True, help_text='YYYYMM format')
    period_end = models.CharField(max_length=10, null=True, blank=True, help_text='YYYYMM format')
    report_date = models.DateField(null=True, blank=True, help_text='Official report date')
    
    # Unit
    unit = models.BigIntegerField(
        default=1,
        help_text='Unit for values (default: 1 VND)'
    )
    
    # Tracking
    source = models.CharField(max_length=50, default='KB_SECURITIES')
    crawled_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'financial_report'
        unique_together = [['company', 'report_type', 'year', 'period', 'term_type']]
        indexes = [
            models.Index(fields=['company', 'report_type', '-year']),
            models.Index(fields=['year', 'period']),
            models.Index(fields=['report_type', 'business_type']),
        ]
        ordering = ['-year', '-period']
    
    def __str__(self):
        return f"{self.company.ticker} - {self.report_type} - {self.year} {self.period}"


class ReportNormDefinition(models.Model):
    """
    Dictionary of all financial line items (ReportNormID)
    One-time data populated from API
    """
    business_type = models.IntegerField(
        help_text='1=General, 2=Securities, 3=Bank, 5=Insurance'
    )
    report_type = models.CharField(
        max_length=10,
        choices=FinancialReport.REPORT_TYPE_CHOICES,
        null=True,
        blank=True,
        help_text='Report type this norm belongs to'
    )
    report_norm_id = models.CharField(
        max_length=20,
        help_text='e.g., 2206, 2216, 4599, etc.'
    )
    
    # Names
    name = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        help_text='Vietnamese name'
    )
    name_en = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        help_text='English name'
    )

    # Unit (from API Content)
    unit = models.CharField(
        max_length=50,
        null=True,
        blank=True,
        help_text='Unit for this norm (e.g., VND, %, Lần)'
    )
    unit_en = models.CharField(
        max_length=50,
        null=True,
        blank=True,
        help_text='English unit'
    )
    unit_cn = models.CharField(
        max_length=50,
        null=True,
        blank=True,
        help_text='Simplified Chinese unit (e.g., RMB, 倍, 次, 天)'
    )
    unit_tw = models.CharField(
        max_length=50,
        null=True,
        blank=True,
        help_text='Traditional Chinese unit (e.g., NT, 倍, 次, 天)'
    )
    
    # Hierarchy (for nested display)
    parent_norm_id = models.CharField(
        max_length=20,
        null=True,
        blank=True,
        help_text='Parent ReportNormID for hierarchy'
    )
    level = models.IntegerField(
        null=True,
        blank=True,
        help_text='Indentation level'
    )
    display_order = models.IntegerField(
        null=True,
        blank=True,
        help_text='Sort order in reports'
    )
    
    # Styling (from API)
    css_style = models.CharField(
        max_length=100,
        null=True,
        blank=True
    )
    bold = models.IntegerField(
        default=0,
        help_text='1=bold, 0=normal'
    )
    
    # Component grouping
    component_name = models.CharField(
        max_length=100,
        null=True,
        blank=True,
        help_text='e.g., "Kết quả kinh doanh", "Tài sản"'
    )
    component_name_cn = models.CharField(
        max_length=100,
        null=True,
        blank=True,
        help_text='Component name in Simplified Chinese'
    )
    component_name_tw = models.CharField(
        max_length=100,
        null=True,
        blank=True,
        help_text='Component name in Traditional Chinese'
    )
    
    # Chinese name translations
    name_cn = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        help_text='Simplified Chinese name (简体中文)'
    )
    name_tw = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        help_text='Traditional Chinese name (繁體中文)'
    )
    
    class Meta:
        db_table = 'report_norm_definition'
        unique_together = [['business_type', 'report_type', 'report_norm_id']]
        indexes = [
            models.Index(fields=['business_type', 'report_type', 'report_norm_id']),
            models.Index(fields=['component_name']),
        ]
    
    def __str__(self):
        type_label = self.report_type or 'UNKNOWN'
        return f"{type_label} BT{self.business_type} - {self.report_norm_id}: {self.name}"


class FinancialReportValue(models.Model):
    """
    Individual line item values - MAIN ANALYTICS TABLE
    Stores actual numeric values for each ReportNormID
    """
    report = models.ForeignKey(
        FinancialReport,
        on_delete=models.CASCADE,
        related_name='values'
    )
    norm = models.ForeignKey(
        ReportNormDefinition,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='values',
        help_text='Resolved norm definition'
    )
    report_norm_id = models.CharField(
        max_length=20,
        help_text='e.g., 2206, 2216, 4599, etc.'
    )
    
    # Single value (current period), supports decimal values
    value = models.DecimalField(
        max_digits=30,
        decimal_places=6,
        null=True,
        blank=True,
        help_text='Primary value (current period)'
    )
    
    is_derived = models.BooleanField(
        default=False,
        help_text='True if computed from raw reports, False if API crawled'
    )
    
    class Meta:
        db_table = 'financial_report_value'
        unique_together = [['report', 'report_norm_id']]
        indexes = [
            models.Index(fields=['report']),
            models.Index(
                fields=['is_derived', 'report', 'norm'],
                name='idx_frv_derived_report_norm',
            ),
            models.Index(
                fields=['report', 'report_norm_id', 'value'],
                name='idx_frv_report_norm_value'
            ),
        ]
    
    def __str__(self):
        return f"{self.report.company.ticker} {self.report.year} {self.report.period} - {self.report_norm_id}"
    
    @property
    def norm_definition(self):
        """Get norm metadata"""
        if self.norm_id:
            return self.norm
        base_qs = ReportNormDefinition.objects.filter(
            business_type=self.report.business_type,
            report_norm_id=self.report_norm_id
        )
        if self.report.report_type:
            match = base_qs.filter(report_type=self.report.report_type).first()
            if match:
                return match
        return base_qs.first()


# ============================================================================
# HEALTH SCORING PIPELINE - CONFIG TABLES
# ============================================================================

class IndustryProfileMapping(models.Model):
    """Map ICB Level 2 industry → scoring profile name"""
    icb_level2 = models.OneToOneField(
        'companies.ICBLevel2',
        on_delete=models.CASCADE,
        primary_key=True,
        related_name='scoring_profile',
    )
    profile_name = models.CharField(
        max_length=50,
        help_text='Profile key in scoring_profiles.json (e.g., ngan_hang, bat_dong_san)'
    )

    class Meta:
        db_table = 'industry_profile_mapping'

    def __str__(self):
        return f"{self.icb_level2} → {self.profile_name}"


class MetricPillarMapping(models.Model):
    """Map (profile + metric) → pillar + weight"""
    PILLAR_CHOICES = [
        ('profitability', 'Profitability'),
        ('growth', 'Growth'),
        ('leverage', 'Leverage'),
        ('efficiency', 'Efficiency'),
        ('valuation', 'Valuation'),
    ]
    profile_name = models.CharField(max_length=50)
    metric_name = models.CharField(max_length=255, help_text='Exact name in report_norm_definition')
    pillar = models.CharField(max_length=50, choices=PILLAR_CHOICES)
    weight = models.DecimalField(max_digits=5, decimal_places=3)
    business_type = models.IntegerField(default=1, help_text="Business type for exact matching in DB")

    class Meta:
        db_table = 'metric_pillar_mapping'
        unique_together = [['profile_name', 'metric_name', 'pillar']]
        indexes = [
            models.Index(fields=['profile_name', 'pillar']),
        ]

    def __str__(self):
        return f"[{self.profile_name}] {self.metric_name} → {self.pillar} (w={self.weight})"


class InverseMetric(models.Model):
    """Metrics where lower value = better (e.g., D/E, P/E, collection days)"""
    metric_name = models.CharField(max_length=255, unique=True)

    class Meta:
        db_table = 'inverse_metrics'

    def __str__(self):
        return self.metric_name


class IndustryWeight(models.Model):
    """5-pillar weights per industry (sum = 100)"""
    icb_level2 = models.OneToOneField(
        'companies.ICBLevel2',
        on_delete=models.CASCADE,
        primary_key=True,
        related_name='scoring_weights',
    )
    profitability_weight = models.IntegerField(default=20)
    growth_weight = models.IntegerField(default=20)
    leverage_weight = models.IntegerField(default=20)
    efficiency_weight = models.IntegerField(default=20)
    valuation_weight = models.IntegerField(default=20)

    class Meta:
        db_table = 'industry_weights'

    def __str__(self):
        return (
            f"{self.icb_level2}: P={self.profitability_weight} G={self.growth_weight} "
            f"L={self.leverage_weight} E={self.efficiency_weight} V={self.valuation_weight}"
        )


class ScoringRefreshLog(models.Model):
    """Track data changes for incremental MV refresh (optional — not used with force_all)"""
    CHANGE_TYPES = [('INSERT', 'Insert'), ('UPDATE', 'Update'), ('DELETE', 'Delete')]

    industry_id = models.BigIntegerField()
    year = models.IntegerField()
    period = models.CharField(max_length=10)
    affected_ticker = models.CharField(max_length=10, blank=True)
    change_type = models.CharField(max_length=10, choices=CHANGE_TYPES)
    changed_at = models.DateTimeField(auto_now_add=True)
    refreshed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'scoring_refresh_log'
        indexes = [
            models.Index(fields=['refreshed_at'], name='idx_refresh_log_pending'),
        ]

    def __str__(self):
        status = 'pending' if not self.refreshed_at else 'done'
        return f"[{status}] {self.affected_ticker} {self.year}/{self.period} ({self.change_type})"


class HealthCurrentPeriod(models.Model):
    """Singleton-like cache per period_type: only current global period."""
    PERIOD_TYPE_CHOICES = [
        ('quarterly', 'Quarterly'),
        ('yearly', 'Yearly'),
    ]

    period_type = models.CharField(max_length=20, choices=PERIOD_TYPE_CHOICES, unique=True)
    year = models.IntegerField()
    period = models.CharField(max_length=10)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'health_current_period'

    def clean(self):
        now = timezone.localtime()
        if self.year > now.year:
            raise ValidationError({'year': 'Year cannot be in the future.'})

        if self.period_type == 'yearly':
            self.period = 'YEAR'

        if self.period_type == 'quarterly' and self.period not in {'Q1', 'Q2', 'Q3', 'Q4'}:
            raise ValidationError({'period': 'Quarterly period must be one of Q1, Q2, Q3, Q4.'})
        if self.period_type == 'quarterly' and self.year == now.year:
            current_quarter = ((now.month - 1) // 3) + 1
            selected_quarter = int(self.period[1])
            if selected_quarter > current_quarter:
                raise ValidationError({'period': 'Quarter cannot exceed current quarter.'})
        if self.period_type == 'yearly' and self.period not in {'YEAR'}:
            raise ValidationError({'period': 'Yearly period is fixed to YEAR.'})

    def __str__(self):
        return f"{self.period_type}: {self.year}/{self.period}"
