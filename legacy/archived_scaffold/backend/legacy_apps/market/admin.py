from django.contrib import admin
from .models import DailyCandle


@admin.register(DailyCandle)
class DailyCandleAdmin(admin.ModelAdmin):
    list_display = ('company', 'date', 'open', 'high', 'low', 'close', 'volume')
    search_fields = ('company__ticker', 'company__name')
    list_filter = ('company', 'date')
    readonly_fields = ('created_at',)
    date_hierarchy = 'date'
    ordering = ('-date', 'company')
    
    fieldsets = (
        ('Basic Info', {
            'fields': ('company', 'date')
        }),
        ('OHLCV Data', {
            'fields': ('open', 'high', 'low', 'close', 'volume')
        }),
        ('Metadata', {
            'fields': ('created_at',)
        }),
    )
