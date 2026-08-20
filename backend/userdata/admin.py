from django.contrib import admin
from .models import Watchlist, ViewHistory, SavedFilter


@admin.register(Watchlist)
class WatchlistAdmin(admin.ModelAdmin):
    list_display = ['user', 'company', 'added_at']
    list_filter = ['added_at']
    search_fields = ['user__email', 'company__ticker']


@admin.register(ViewHistory)
class ViewHistoryAdmin(admin.ModelAdmin):
    list_display = ['user', 'company', 'view_count', 'viewed_at']
    list_filter = ['viewed_at']
    search_fields = ['user__email', 'company__ticker']


@admin.register(SavedFilter)
class SavedFilterAdmin(admin.ModelAdmin):
    list_display = ['user', 'name', 'created_at']
    list_filter = ['created_at']
    search_fields = ['user__email', 'name']
