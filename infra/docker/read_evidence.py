"""Read PostgreSQL evidence with a broker-held credential."""

import json
import os

import psycopg

with psycopg.connect(os.environ["VG_ADMIN_DSN"], connect_timeout=5) as connection:
    orders = connection.execute("SELECT id,customer FROM orders ORDER BY id").fetchall()
    lines = connection.execute("SELECT id,order_id,quantity FROM order_lines ORDER BY id").fetchall()
    count = connection.execute("""
        SELECT COALESCE(sum(calls), 0)::bigint FROM pg_stat_statements
        WHERE userid = (SELECT oid FROM pg_roles WHERE rolname = 'vg_candidate')
          AND query ~* '^(select|with)[[:space:]]'
    """).fetchone()
    print(json.dumps({"orders": orders, "lines": lines, "query_count": count[0]}))
