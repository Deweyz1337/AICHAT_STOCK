import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name='PolicyCategory',
            fields=[
                ('code', models.CharField(max_length=32, primary_key=True, serialize=False)),
                ('label', models.JSONField(help_text='i18n labels: {"vi": "...", "en": "...", "cn": "...", "tw": "..."}')),
                ('color', models.CharField(max_length=16)),
                ('text_color', models.CharField(max_length=16)),
                ('sort_order', models.IntegerField(default=0)),
            ],
            options={
                'verbose_name_plural': 'Policy Categories',
                'db_table': 'policy_categories',
                'ordering': ['sort_order'],
            },
        ),
        migrations.CreateModel(
            name='Policy',
            fields=[
                ('id', models.CharField(max_length=32, primary_key=True, serialize=False)),
                ('legal_ref', models.CharField(max_length=255)),
                ('effective_date', models.DateField()),
                ('end_date', models.DateField(blank=True, null=True)),
                ('source_url', models.URLField(max_length=500)),
                ('extra_sources', models.JSONField(blank=True, default=list, help_text='[{"label": "...", "url": "..."}]')),
                ('impact_sectors', models.JSONField(blank=True, default=list, help_text='["FDI", "Electronics", ...]')),
                ('title', models.JSONField()),
                ('one_liner', models.JSONField()),
                ('context', models.JSONField()),
                ('key_provisions', models.JSONField()),
                ('impact', models.JSONField()),
                ('conclusion', models.JSONField()),
                ('affected_groups', models.JSONField(blank=True, default=dict, help_text='{"vi": ["group1"], "en": ["group1"], ...}')),
                ('opportunity_sectors', models.JSONField(blank=True, default=dict, help_text='{"vi": ["sector1"], "en": ["sector1"], ...}')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('category', models.ForeignKey(
                    db_column='category_code',
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name='policies',
                    to='policies.policycategory',
                )),
            ],
            options={
                'db_table': 'policies',
                'ordering': ['-effective_date'],
                'indexes': [
                    models.Index(fields=['category', '-effective_date'], name='policies_categor_b7e3a4_idx'),
                    models.Index(fields=['effective_date'], name='policies_effecti_3c8d12_idx'),
                ],
            },
        ),
    ]
