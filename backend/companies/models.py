from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator
from django.utils import timezone
from django.utils.text import slugify


class ICBLevel1(models.Model):
    """ICB Industry (Level 1) - cấp cao nhất"""
    
    name = models.CharField(max_length=255, unique=True, help_text="Tên (VN)")
    name_en = models.CharField(max_length=255, blank=True, help_text="English name")
    name_cn = models.CharField(max_length=255, blank=True, help_text="简体中文")
    name_tw = models.CharField(max_length=255, blank=True, help_text="繁體中文")
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'icb_level1'
        verbose_name = 'ICB Level 1 (Industry)'
        verbose_name_plural = 'ICB Level 1 (Industries)'
        ordering = ['name']
    
    def __str__(self):
        return self.name


class ICBLevel2(models.Model):
    """ICB Supersector (Level 2) - thuộc Industry (L1)"""
    
    icb_level1 = models.ForeignKey(
        ICBLevel1,
        on_delete=models.CASCADE,
        related_name='icb_level2s',
        help_text="ICB Level 1 (Industry)"
    )
    name = models.CharField(max_length=255, help_text="Tên (VN)")
    name_en = models.CharField(max_length=255, blank=True, help_text="English name")
    name_cn = models.CharField(max_length=255, blank=True, help_text="简体中文")
    name_tw = models.CharField(max_length=255, blank=True, help_text="繁體中文")
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'icb_level2'
        verbose_name = 'ICB Level 2 (Supersector)'
        verbose_name_plural = 'ICB Level 2 (Supersectors)'
        ordering = ['icb_level1', 'name']
        unique_together = ['icb_level1', 'name']
    
    def __str__(self):
        return f"{self.icb_level1.name} > {self.name}"


class ICBLevel3(models.Model):
    """ICB Sector (Level 3) - thuộc Supersector (L2)"""
    
    icb_level2 = models.ForeignKey(
        ICBLevel2,
        on_delete=models.CASCADE,
        related_name='icb_level3s',
        help_text="ICB Level 2 (Supersector)"
    )
    name = models.CharField(max_length=255, help_text="Tên (VN)")
    name_en = models.CharField(max_length=255, blank=True, help_text="English name")
    name_cn = models.CharField(max_length=255, blank=True, help_text="简体中文")
    name_tw = models.CharField(max_length=255, blank=True, help_text="繁體中文")
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'icb_level3'
        verbose_name = 'ICB Level 3 (Sector)'
        verbose_name_plural = 'ICB Level 3 (Sectors)'
        ordering = ['icb_level2', 'name']
        unique_together = ['icb_level2', 'name']
    
    def __str__(self):
        return f"{self.icb_level2.name} > {self.name}"


class ICBLevel4(models.Model):
    """ICB Subsector (Level 4) - thuộc Sector (L3)"""
    
    icb_level3 = models.ForeignKey(
        ICBLevel3,
        on_delete=models.CASCADE,
        related_name='icb_level4s',
        help_text="ICB Level 3 (Sector)"
    )
    name = models.CharField(max_length=255, help_text="Tên (VN)")
    name_en = models.CharField(max_length=255, blank=True, help_text="English name")
    name_cn = models.CharField(max_length=255, blank=True, help_text="简体中文")
    name_tw = models.CharField(max_length=255, blank=True, help_text="繁體中文")
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'icb_level4'
        verbose_name = 'ICB Level 4 (Subsector)'
        verbose_name_plural = 'ICB Level 4 (Subsectors)'
        ordering = ['icb_level3', 'name']
        unique_together = ['icb_level3', 'name']
    
    def __str__(self):
        return f"{self.icb_level3.name} > {self.name}"


class ICBLevel5(models.Model):
    """ICB Subsector (Level 5) - chi tiết nhất, thuộc Subsector (L4)"""
    
    icb_level4 = models.ForeignKey(
        ICBLevel4,
        on_delete=models.CASCADE,
        related_name='icb_level5s',
        help_text="ICB Level 4 (Subsector)"
    )
    name = models.CharField(max_length=255, help_text="Tên (VN)")
    name_en = models.CharField(max_length=255, blank=True, help_text="English name")
    name_cn = models.CharField(max_length=255, blank=True, help_text="简体中文")
    name_tw = models.CharField(max_length=255, blank=True, help_text="繁體中文")
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'icb_level5'
        verbose_name = 'ICB Level 5 (Subsector)'
        verbose_name_plural = 'ICB Level 5 (Subsectors)'
        ordering = ['icb_level4', 'name']
        unique_together = ['icb_level4', 'name']
    
    def __str__(self):
        return f"{self.icb_level4.name} > {self.name}"
    
    def get_icb_level1(self):
        """Lấy ICB Level 1 của Level 5 này thông qua hierarchy"""
        return self.icb_level4.icb_level3.icb_level2.icb_level1


# Backward compatibility aliases (deprecated)
Sector = ICBLevel1
Industry = ICBLevel5


class Tag(models.Model):
    """Tag cho bài viết (VD: merger, acquisition, dividend)"""
    
    name = models.CharField(max_length=100, unique=True, help_text="Tên tag")
    slug = models.SlugField(max_length=100, unique=True, help_text="Slug cho URL")
    description = models.TextField(blank=True, help_text="Mô tả về tag")
    
    # Metadata
    usage_count = models.IntegerField(default=0, help_text="Số lần được sử dụng")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'tags'
        verbose_name = 'Tag'
        verbose_name_plural = 'Tags'
        ordering = ['name']
    
    def __str__(self):
        return self.name
    
    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)


class Company(models.Model):
    """Thông tin công ty chứng khoán"""
    
    EXCHANGE_CHOICES = [
        ('HOSE', 'Sở Giao dịch Chứng khoán TP.HCM'),
        ('HNX', 'Sở Giao dịch Chứng khoán Hà Nội'),
        ('UPCOM', 'Sàn giao dịch UPCOM'),
    ]
    
    # Basic Information
    ticker = models.CharField(
        max_length=10,
        unique=True,
        help_text='Stock ticker symbol (e.g., VNM, VCB)'
    )
    name = models.CharField(
        max_length=255,
        help_text='Full company name (VN)'
    )
    name_en = models.CharField(
        max_length=255,
        blank=True,
        help_text='English name'
    )
    name_cn = models.CharField(
        max_length=255,
        blank=True,
        help_text='简体中文'
    )
    name_tw = models.CharField(
        max_length=255,
        blank=True,
        help_text='繁體中文'
    )
    exchange = models.CharField(
        max_length=10,
        choices=EXCHANGE_CHOICES,
        default='HOSE',
        help_text='Trading exchange (HOSE, HNX, or UPCOM)'
    )
    icb_level1 = models.ForeignKey(
        ICBLevel1,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='companies',
        help_text="ICB Level 1 (Industry)"
    )
    icb_level2 = models.ForeignKey(
        ICBLevel2,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='companies',
        help_text="ICB Level 2 (Supersector)"
    )
    icb_level3 = models.ForeignKey(
        ICBLevel3,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='companies',
        help_text="ICB Level 3 (Sector)"
    )
    icb_level4 = models.ForeignKey(
        ICBLevel4,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='companies',
        help_text="ICB Level 4 (Subsector)"
    )
    icb_level5 = models.ForeignKey(
        ICBLevel5,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='companies',
        help_text="ICB Level 5 (Subsector)"
    )
    
    # Description
    description = models.TextField(blank=True, help_text="Mô tả về công ty")
    history = models.TextField(blank=True, help_text="Lịch sử hình thành và phát triển")
    
    # Additional info
    # NOTE: website, latest_market_cap, latest_outstanding_shares have been REMOVED
    # Market data is now in market.models.CompanyStockInfo
    established_year = models.IntegerField(null=True, blank=True,
                                          validators=[MinValueValidator(1900)])
    
    # Metadata
    is_active = models.BooleanField(default=True,
                                   help_text="Công ty có đang giao dịch không")
    last_updated = models.DateTimeField(null=True, blank=True,
                                       help_text="Lần cập nhật data gần nhất")
    
    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'companies'
        verbose_name = 'Company'
        verbose_name_plural = 'Companies'
        ordering = ['ticker']
        indexes = [
            models.Index(fields=['ticker']),
            models.Index(fields=['exchange']),
            models.Index(fields=['icb_level1', 'icb_level5']),
            models.Index(fields=['is_active']),
        ]
    
    def __str__(self):
        return f"{self.ticker} - {self.name}"
    
    def save(self, *args, **kwargs):
        # Uppercase ticker
        self.ticker = self.ticker.upper()
        # Update last_updated
        self.last_updated = timezone.now()
        super().save(*args, **kwargs)

class Article(models.Model):
    """Bài viết/Tin tức liên quan công ty"""
    
    CATEGORY_CHOICES = [
        ('company', 'Tin công ty'),
        ('industry', 'Tin ngành'),
        ('market', 'Tin thị trường'),
        ('general', 'Tin tổng hợp'),
    ]
    
    ARTICLE_TYPE_CHOICES = [
        ('news', 'Tin tức'),
        ('analysis', 'Phân tích'),
        ('report', 'Báo cáo'),
        ('announcement', 'Thông báo'),
        ('interview', 'Phỏng vấn'),
    ]
    
    # Many-to-many relationship với Company
    companies = models.ManyToManyField(
        Company, 
        related_name='articles',
        blank=True,
        help_text="Các công ty liên quan đến bài viết"
    )
    
    # Content
    title = models.CharField(max_length=500, help_text="Tiêu đề bài viết")
    summary = models.TextField(blank=True, help_text="Tóm tắt ngắn")
    content = models.TextField(blank=True, help_text="Nội dung đầy đủ")
    
    # Source
    source = models.CharField(max_length=100, blank=True,
                             help_text="Nguồn (VD: CafeF, VNDirect)")
    source_url = models.URLField(max_length=1000, unique=True,
                                help_text="URL bài gốc (dùng để dedup)")
    image_url = models.URLField(max_length=1000, blank=True,
                               help_text="URL hình thumbnail")
    
    # Category & Type
    category = models.CharField(max_length=50, choices=CATEGORY_CHOICES, 
                               blank=True,
                               help_text="Danh mục bài viết")
    article_type = models.CharField(max_length=20, choices=ARTICLE_TYPE_CHOICES,
                                   default='news',
                                   help_text="Loại bài viết")
    
    # Tags - Many-to-Many relationship
    tags = models.ManyToManyField(
        Tag,
        related_name='articles',
        blank=True,
        help_text="Các tags của bài viết"
    )
    
    # Timestamps
    published_at = models.DateTimeField(help_text="Thời gian bài viết được đăng")
    crawled_at = models.DateTimeField(auto_now_add=True,
                                     help_text="Thời gian crawl về")
    
    # Metadata
    is_featured = models.BooleanField(default=False,
                                     help_text="Bài viết nổi bật")
    view_count = models.IntegerField(default=0,
                                    validators=[MinValueValidator(0)],
                                    help_text="Số lượt xem")
    
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        db_table = 'articles'
        verbose_name = 'Article'
        verbose_name_plural = 'Articles'
        ordering = ['-published_at']
        indexes = [
            models.Index(fields=['-published_at']),
            models.Index(fields=['source']),
            models.Index(fields=['category']),
            models.Index(fields=['article_type']),
            models.Index(fields=['is_featured', '-published_at']),
        ]
    
    def __str__(self):
        return f"{self.title[:50]}"
    
    def get_related_companies(self):
        """Lấy danh sách công ty liên quan"""
        return self.companies.all()
    
    def get_company_tickers(self):
        """Lấy danh sách ticker của các công ty liên quan"""
        return ", ".join([c.ticker for c in self.companies.all()])


# NOTE: DailyCandle model has been moved to market.models
# Daily candle data is served from the active CLAW read layer.

# NOTE: FinancialMetrics model has been REMOVED
# All stock metrics are now consolidated in market.models.CompanyStockInfo
# Historical financial data is stored in financials.models.FinancialReport + FinancialReportValue


class OwnershipType(models.Model):
    """Loại sở hữu cổ phần (58 loại từ API)"""
    
    code = models.CharField(max_length=50, unique=True, help_text="Mã loại sở hữu (e.g., CN_TN, TC_NN)")
    name = models.CharField(max_length=200, help_text="Tên đầy đủ từ API (NM field)")
    
    class Meta:
        db_table = 'ownership_type'
        verbose_name = "Loại sở hữu"
        verbose_name_plural = "Loại sở hữu"
        ordering = ['name']
    
    def __str__(self):
        return self.name



class CompanyOwnership(models.Model):
    """Dữ liệu sở hữu cổ phần của công ty"""
    
    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name='ownerships',
        help_text="Công ty"
    )
    ownership_type = models.ForeignKey(
        OwnershipType,
        on_delete=models.CASCADE,
        related_name='company_ownerships',
        help_text="Loại sở hữu"
    )
    ratio = models.DecimalField(
        max_digits=6, 
        decimal_places=2, 
        null=True, 
        blank=True,
        help_text="Tỷ lệ sở hữu (%) - OR field"
    )
    shares = models.BigIntegerField(
        null=True, 
        blank=True,
        help_text="Số cổ phần nắm giữ - SH field"
    )
    report_date = models.DateField(
        help_text="Ngày báo cáo - D field"
    )
    
    class Meta:
        db_table = 'company_ownership'
        verbose_name = "Sở hữu cổ phần"
        verbose_name_plural = "Sở hữu cổ phần"
        unique_together = ['company', 'ownership_type', 'report_date']
        ordering = ['company', '-report_date', '-ratio']
        indexes = [
            models.Index(fields=['company', 'report_date']),
            models.Index(fields=['ownership_type', 'ratio']),
        ]
    
    def __str__(self):
        return f"{self.company.ticker} - {self.ownership_type.name}: {self.ratio}%"


class CompanySubsidiary(models.Model):
    """Công ty con/liên kết của công ty (Subsidiaries từ API)"""
    
    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name='subsidiaries',
        help_text="Công ty mẹ"
    )
    name = models.CharField(max_length=500, help_text="Tên công ty con - NM field")
    charter_capital = models.BigIntegerField(null=True, blank=True, help_text="Vốn điều lệ - CC field")
    ownership_ratio = models.DecimalField(
        max_digits=6, 
        decimal_places=2, 
        null=True, 
        blank=True,
        help_text="Tỷ lệ sở hữu (%) - OR field"
    )
    currency = models.CharField(max_length=10, default='VND', help_text="Đơn vị tiền tệ - CR field")
    report_date = models.DateField(help_text="Ngày báo cáo - D field")
    
    class Meta:
        db_table = 'company_subsidiary'
        verbose_name = "Công ty con"
        verbose_name_plural = "Công ty con"
        unique_together = ['company', 'name', 'report_date']
        ordering = ['company', '-report_date', '-ownership_ratio']
    
    def __str__(self):
        return f"{self.company.ticker} → {self.name}: {self.ownership_ratio}%"


class CompanyShareholder(models.Model):
    """Cổ đông lớn của công ty (Shareholders từ API)"""
    
    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name='shareholders',
        help_text="Công ty"
    )
    name = models.CharField(max_length=500, help_text="Tên cổ đông - NM field")
    shares = models.BigIntegerField(null=True, blank=True, help_text="Số cổ phần nắm giữ - V field")
    ownership_ratio = models.DecimalField(
        max_digits=6, 
        decimal_places=2, 
        null=True, 
        blank=True,
        help_text="Tỷ lệ sở hữu (%) - OR field"
    )
    report_date = models.DateField(help_text="Ngày chốt sở hữu - D field")
    
    class Meta:
        db_table = 'company_shareholder'
        verbose_name = "Cổ đông lớn"
        verbose_name_plural = "Cổ đông lớn"
        unique_together = ['company', 'name', 'report_date']
        ordering = ['company', '-report_date', '-ownership_ratio']
    
    def __str__(self):
        return f"{self.company.ticker} - {self.name}: {self.ownership_ratio}%"
