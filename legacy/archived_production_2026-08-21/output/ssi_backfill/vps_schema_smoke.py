from __future__ import annotations

import psycopg


def main() -> None:
    tables = [
        "company_event_timeline",
        "cash_dividend_yield",
        "price_adjustment_factor",
        "corporate_action_group",
        "corporate_action_raw",
        "corporate_action_normalized",
    ]
    with psycopg.connect("dbname=openclaw user=ubuntu") as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'tradingweb_events'
                ORDER BY table_name
                """
            )
            print("## tables")
            for (name,) in cur.fetchall():
                print(name)
            for table in tables:
                cur.execute(
                    """
                    SELECT column_name, data_type
                    FROM information_schema.columns
                    WHERE table_schema = 'tradingweb_events'
                      AND table_name = %s
                    ORDER BY ordinal_position
                    """,
                    [table],
                )
                print(f"## {table}")
                for name, data_type in cur.fetchall():
                    print(f"{name}:{data_type}")


if __name__ == "__main__":
    main()
