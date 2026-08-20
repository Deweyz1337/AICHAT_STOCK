from django.db import migrations, models


class Migration(migrations.Migration):
    """
    Drop redundant single-column index on is_published.
    Composite index policies_is_publ_eff_idx covers published list filters.
    """

    dependencies = [
        ("policies", "0002_policy_is_published"),
    ]

    operations = [
        migrations.AlterField(
            model_name="policy",
            name="is_published",
            field=models.BooleanField(
                default=True,
                help_text=(
                    "If unchecked, policy is hidden from the public policies API (draft)."
                ),
            ),
        ),
    ]
