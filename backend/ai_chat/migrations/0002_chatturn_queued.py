from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("ai_chat", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="chatturn",
            name="status",
            field=models.CharField(
                choices=[
                    ("admitted", "Admitted"),
                    ("queued", "Queued"),
                    ("running", "Running"),
                    ("completed", "Completed"),
                    ("failed", "Failed"),
                    ("cancel_requested", "Cancel requested"),
                    ("cancelled", "Cancelled"),
                ],
                db_index=True,
                default="admitted",
                max_length=32,
            ),
        ),
    ]
