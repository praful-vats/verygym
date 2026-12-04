"""Trusted fixture loader. Used only by the database initialization container."""

import json
import os
from pathlib import Path

import psycopg
from psycopg import sql

fixture = json.loads(Path("/workspace/fixture.json").read_text(encoding="utf-8"))
with psycopg.connect(os.environ["VG_ADMIN_DSN"], connect_timeout=5) as connection:
    connection.execute("CREATE EXTENSION pg_stat_statements")
    connection.execute("CREATE TABLE orders (id integer PRIMARY KEY, customer text NOT NULL)")
    connection.execute("""
        CREATE TABLE order_lines (
            id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            order_id integer NOT NULL REFERENCES orders,
            quantity integer NOT NULL CHECK (quantity > 0)
        )
    """)
    connection.execute("CREATE INDEX ON order_lines(order_id)")
    connection.execute(sql.SQL("CREATE ROLE vg_candidate LOGIN PASSWORD {}").format(
        sql.Literal(os.environ["VG_CANDIDATE_PASSWORD"])
    ))
    connection.execute("ALTER ROLE vg_candidate SET default_transaction_read_only TO on")
    connection.execute("ALTER ROLE vg_candidate SET statement_timeout TO '5s'")
    connection.execute("REVOKE CREATE, TEMPORARY ON DATABASE app FROM PUBLIC")
    connection.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
    connection.execute("GRANT SELECT ON orders, order_lines TO vg_candidate")
    with connection.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO orders VALUES (%s, %s)",
            [(order["order_id"], order["customer"]) for order in fixture],
        )
        cursor.executemany(
            "INSERT INTO order_lines(order_id,quantity) VALUES (%s, %s)",
            [(order["order_id"], units) for order in fixture for units in order["lines"]],
        )
