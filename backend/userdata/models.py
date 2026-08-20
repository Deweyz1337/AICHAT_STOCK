from django.conf import settings
from django.db import models


class Watchlist(models.Model):
    """Danh sách cổ phiếu theo dõi của user."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='watchlist')
    company = models.ForeignKey('companies.Company', on_delete=models.CASCADE, related_name='watchers')
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'userdata_watchlist'
        unique_together = ('user', 'company')
        ordering = ['-added_at']

    def __str__(self):
        return f"{self.user.email} → {self.company.ticker}"


class ViewHistory(models.Model):
    """Lịch sử xem cổ phiếu."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='view_history')
    company = models.ForeignKey('companies.Company', on_delete=models.CASCADE, related_name='viewers')
    viewed_at = models.DateTimeField(auto_now=True)
    view_count = models.IntegerField(default=1)

    class Meta:
        db_table = 'userdata_viewhistory'
        unique_together = ('user', 'company')
        ordering = ['-viewed_at']

    def __str__(self):
        return f"{self.user.email} viewed {self.company.ticker} x{self.view_count}"


class SavedFilter(models.Model):
    """Bộ lọc đã lưu của user."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='saved_filters')
    name = models.CharField(max_length=100)
    filter_params = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'userdata_savedfilter'
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user.email}: {self.name}"
