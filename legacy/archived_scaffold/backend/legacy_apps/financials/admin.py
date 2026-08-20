from django import forms
from django.contrib import admin
from django.utils import timezone

from .models import HealthCurrentPeriod


class HealthCurrentPeriodAdminForm(forms.ModelForm):
    year = forms.TypedChoiceField(choices=(), coerce=int)
    period = forms.ChoiceField(choices=(), required=False)

    class Meta:
        model = HealthCurrentPeriod
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        now = timezone.localtime()
        current_year = now.year
        current_quarter = ((now.month - 1) // 3) + 1

        self.fields['year'].choices = [(y, str(y)) for y in range(current_year, 1999, -1)]
        self.fields['year'].widget.attrs['data-server-current-year'] = str(current_year)
        self.fields['year'].widget.attrs['data-server-current-quarter'] = str(current_quarter)
        self.fields['period'].widget.attrs['data-server-current-year'] = str(current_year)
        self.fields['period'].widget.attrs['data-server-current-quarter'] = str(current_quarter)

        period_type = self._selected_period_type()
        selected_year = self._selected_year(default_year=current_year)
        self.fields['period'].choices = self._period_choices(period_type, selected_year, now)
        if period_type == 'yearly':
            self.fields['period'].initial = 'YEAR'

    def _selected_period_type(self):
        if self.data.get('period_type'):
            return self.data['period_type']
        if getattr(self.instance, 'period_type', None):
            return self.instance.period_type
        return 'quarterly'

    def _selected_year(self, default_year: int):
        raw = self.data.get('year')
        if raw:
            try:
                return int(raw)
            except (TypeError, ValueError):
                return default_year
        if getattr(self.instance, 'year', None):
            return int(self.instance.year)
        return default_year

    def _period_choices(self, period_type: str, year: int, now):
        if period_type == 'yearly':
            return [('YEAR', 'YEAR')]

        current_quarter = ((now.month - 1) // 3) + 1
        max_quarter = current_quarter if year == now.year else 4
        return [(f'Q{i}', f'Q{i}') for i in range(1, max_quarter + 1)]

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get('period_type') == 'yearly':
            cleaned_data['period'] = 'YEAR'
        return cleaned_data


@admin.register(HealthCurrentPeriod)
class HealthCurrentPeriodAdmin(admin.ModelAdmin):
    form = HealthCurrentPeriodAdminForm
    list_display = ('period_type', 'year', 'period', 'updated_at')
    list_filter = ('period_type',)
    search_fields = ('period_type', 'year', 'period')
    ordering = ('period_type',)
    readonly_fields = ('period_type', 'updated_at')

    def get_fields(self, request, obj=None):
        fields = ['period_type', 'year']
        if not obj or obj.period_type == 'quarterly':
            fields.append('period')
        fields.append('updated_at')
        return fields

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    class Media:
        js = ('financials/health_current_period_admin.js',)
