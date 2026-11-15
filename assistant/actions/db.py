"""MySQL access helpers for custom actions."""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Iterator

import pymysql
from pymysql.cursors import DictCursor


def _connection() -> pymysql.connections.Connection:
    return pymysql.connect(
        host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        port=int(os.getenv("MYSQL_PORT", "3307")),
        user=os.getenv("MYSQL_USER", ""),
        password=os.getenv("MYSQL_PASSWORD", ""),
        database=os.getenv("MYSQL_DATABASE", "ecommerce_cs"),
        charset="utf8mb4",
        cursorclass=DictCursor,
        autocommit=True,
        connect_timeout=5,
    )


@contextmanager
def mysql_cursor() -> Iterator[DictCursor]:
    """Open a short-lived cursor and always close the connection."""
    connection = _connection()
    try:
        with connection.cursor() as cursor:
            yield cursor
    finally:
        connection.close()
