from django.db import models
from django.core.validators import MinValueValidator
from companies.models import Company


class DailyCandle(models.Model):
    """Nến ngày - OHLCV data"""
    
    # Relationship
    company = models.ForeignKey(
        Company, 
        on_delete=models.CASCADE,
        related_name='daily_candles',
        help_text="Công ty"
    )
    
    # Date
    date = models.DateField(help_text="Ngày giao dịch")
    
    # OHLCV - Core data
    open = models.DecimalField(
        max_digits=15, 
        decimal_places=2,
        help_text="Giá mở cửa"
    )
    high = models.DecimalField(
        max_digits=15, 
        decimal_places=2,
        help_text="Giá cao nhất trong ngày"
    )
    low = models.DecimalField(
        max_digits=15, 
        decimal_places=2,
        help_text="Giá thấp nhất trong ngày"
    )
    close = models.DecimalField(
        max_digits=15, 
        decimal_places=2,
        help_text="Giá đóng cửa"
    )
    volume = models.BigIntegerField(
        validators=[MinValueValidator(0)],
        help_text="Khối lượng giao dịch (số cổ phiếu)"
    )
    value = models.BigIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
        help_text="Giá trị giao dịch (VND) - optional for historical data"
    )
    
    # Metadata
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        db_table = 'daily_candles'
        verbose_name = 'Daily Candle'
        verbose_name_plural = 'Daily Candles'
        ordering = ['-date']
        unique_together = ('company', 'date')
        indexes = [
            models.Index(fields=['-date']),
            models.Index(fields=['company', '-date']),
        ]
    
    def __str__(self):
        return f"{self.company.ticker} - {self.date}"
    
    def clean(self):
        """Validate OHLC logic"""
        from django.core.exceptions import ValidationError
        
        if self.low > self.open or self.low > self.close:
            raise ValidationError('Giá thấp nhất không thể cao hơn giá mở/đóng cửa')
        
        if self.high < self.open or self.high < self.close:
            raise ValidationError('Giá cao nhất không thể thấp hơn giá mở/đóng cửa')
        
        if self.low > self.high:
            raise ValidationError('Giá thấp nhất không thể cao hơn giá cao nhất')
    
    @property
    def change(self):
        """Price change"""
        return self.close - self.open
    
    @property
    def change_percent(self):
        """Percentage change"""
        if self.open > 0:
            return (self.change / self.open) * 100
        return 0


class CompanyStockInfo(models.Model):
    """
    Latest stock information snapshot from KB Securities
    Includes PE, PB, ROE, ROA, and other computed metrics
    One row per company, updated daily
    """
    
    company = models.OneToOneField(
        Company,
        on_delete=models.CASCADE,
        related_name='stock_info',
        help_text="Company"
    )
    
    # Financial Ratios
    pe_ratio = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Price-to-Earnings ratio (PER)"
    )
    pb_ratio = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Price-to-Book ratio (PBR)"
    )
    roe = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Return on Equity (%)"
    )
    roa = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Return on Assets (%)"
    )
    eps = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Earnings per Share (VND)"
    )
    bvps = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Book Value per Share (VND)"
    )
    
    # Market Cap & Beta
    market_cap = models.BigIntegerField(
        null=True,
        blank=True,
        help_text="Market Capitalization (VND)"
    )
    beta = models.DecimalField(
        max_digits=6,
        decimal_places=3,
        null=True,
        blank=True,
        help_text="Beta coefficient"
    )
    
    # Price Changes (precomputed daily)
    change_1d = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, help_text="1-day price change %")
    change_1w = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, help_text="1-week price change %")
    change_1m = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Price change % last 1 month (CMCM)"
    )
    change_6m = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, help_text="6-month price change %")
    change_1y = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Price change % last 1 year (CMCY)"
    )
    change_3y = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, help_text="3-year price change %")
    change_ytd = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Price change % year-to-date (CMCYE)"
    )
    
    # Volume metrics (precomputed daily)
    volume = models.BigIntegerField(null=True, blank=True, help_text="Latest day trading volume")
    total_volume = models.BigIntegerField(null=True, blank=True, help_text="Total trading volume (TT)")
    avg_volume_30d = models.BigIntegerField(null=True, blank=True, help_text="Average volume over last 30 days")
    
    # 52-week High/Low
    high_52w = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="52-week high price (MAP52)"
    )
    high_52w_date = models.DateField(
        null=True,
        blank=True,
        help_text="52-week high date (MAD52)"
    )
    low_52w = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="52-week low price (MIP52)"
    )
    low_52w_date = models.DateField(
        null=True,
        blank=True,
        help_text="52-week low date (MID52)"
    )
    
    # Foreign (NN - Nước ngoài)
    foreign_room = models.BigIntegerField(
        null=True,
        blank=True,
        help_text="Foreign room - remaining shares foreigners can buy"
    )
    foreign_buy = models.BigIntegerField(
        null=True,
        blank=True,
        help_text="Foreign buy volume"
    )
    foreign_sell = models.BigIntegerField(
        null=True,
        blank=True,
        help_text="Foreign sell volume"
    )
    foreign_ownership_pct = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Foreign ownership percentage (FTO)"
    )
    
    # Dividend
    cash_dividend = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Cash dividend (VND)"
    )
    dividend_yield = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Dividend yield (%)"
    )
    
    # Metadata
    last_updated = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'company_stock_info'
        verbose_name = 'Company Stock Info'
        verbose_name_plural = 'Company Stock Info'
    
    def __str__(self):
        return f"{self.company.ticker} - PE: {self.pe_ratio}, PB: {self.pb_ratio}"
