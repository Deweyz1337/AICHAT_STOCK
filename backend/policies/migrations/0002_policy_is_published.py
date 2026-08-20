from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("policies", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="policy",
            name="is_published",
            field=models.BooleanField(
                db_index=True,
                default=True,
                help_text="If unchecked, policy is hidden from the public policies API (draft).",
            ),
        ),
        migrations.AddIndex(
            model_name="policy",
            index=models.Index(
                fields=["is_published", "-effective_date"],
                name="policies_is_publ_eff_idx",
            ),
        ),
    ]
