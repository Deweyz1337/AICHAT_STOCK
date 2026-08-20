from django.db import migrations

# market_daily.price_history is owned by the CLAW pipeline on production.
# This migration only adds IC prereference columns (IF NOT EXISTS).
#
# On empty databases (CI / fresh Postgres), CREATE SCHEMA/TABLE IF NOT EXISTS
# provides a minimal stub so RunSQL does not fail with:
#   schema "market_daily" does not exist
# On production the real table already exists, so CREATE is a no-op.


class Migration(migrations.Migration):
    dependencies = []

    operations = [
        migrations.RunSQL(
            sql="""
            CREATE SCHEMA IF NOT EXISTS market_daily;

            CREATE TABLE IF NOT EXISTS market_daily.price_history (
                symbol varchar(32) NOT NULL,
                trading_date date NOT NULL,
                open_price double precision,
                close_price double precision
            );

            ALTER TABLE market_daily.price_history
              ADD COLUMN IF NOT EXISTS ic_prereference_close double precision,
              ADD COLUMN IF NOT EXISTS ic_prereference_close_source varchar(64),
              ADD COLUMN IF NOT EXISTS ic_prereference_close_factor double precision,
              ADD COLUMN IF NOT EXISTS ic_prereference_close_exright_date date,
              ADD COLUMN IF NOT EXISTS ic_prereference_close_computed_at timestamptz;
            """,
            reverse_sql="""
            ALTER TABLE market_daily.price_history
              DROP COLUMN IF EXISTS ic_prereference_close_computed_at,
              DROP COLUMN IF EXISTS ic_prereference_close_exright_date,
              DROP COLUMN IF EXISTS ic_prereference_close_factor,
              DROP COLUMN IF EXISTS ic_prereference_close_source,
              DROP COLUMN IF EXISTS ic_prereference_close;
            """,
        )
    ]
