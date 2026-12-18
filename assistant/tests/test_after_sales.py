"""Standalone action/database tests; run with the Rasa virtual environment."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from actions.chat import is_casual_smalltalk  # noqa: E402
from actions.db import BusinessRuleError, create_return_ticket, update_shipping_address  # noqa: E402


class _FakeCursor:
    def __init__(self, order: dict | None, ticket: dict | None = None) -> None:
        self.order = order
        self.ticket = ticket
        self.current = None
        self.statements: list[tuple[str, tuple]] = []

    def __enter__(self) -> "_FakeCursor":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def execute(self, sql: str, params: tuple = ()) -> None:
        normalized = " ".join(sql.split())
        self.statements.append((normalized, params))
        if normalized.startswith("SELECT order_id, status FROM orders"):
            self.current = self.order
        elif normalized.startswith("SELECT ticket_no"):
            self.current = self.ticket
        elif normalized.startswith("SELECT o.order_id, o.status, c.phone"):
            self.current = self.order
        else:
            self.current = None

    def fetchone(self) -> dict | None:
        return self.current


class _FakeConnection:
    def __init__(self, order: dict | None, ticket: dict | None = None) -> None:
        self.fake_cursor = _FakeCursor(order, ticket)
        self.commits = 0
        self.rollbacks = 0
        self.closed = False

    def cursor(self) -> _FakeCursor:
        return self.fake_cursor

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1

    def close(self) -> None:
        self.closed = True


class AfterSalesDatabaseTests(unittest.TestCase):
    def test_return_ticket_is_inserted_once(self) -> None:
        connection = _FakeConnection({"order_id": 3, "status": "delivered"})
        with patch("actions.db._connection", return_value=connection):
            result = create_return_ticket("1234567890", "商品损坏")
        self.assertTrue(result["created"])
        self.assertEqual(connection.commits, 1)
        self.assertTrue(
            any("INSERT INTO after_sales_tickets" in sql for sql, _ in connection.fake_cursor.statements)
        )
        self.assertTrue(connection.closed)

    def test_existing_return_ticket_is_reused(self) -> None:
        existing = {"ticket_no": "RET001", "type": "return", "status": "pending_review", "reason": "尺寸不合适"}
        connection = _FakeConnection({"order_id": 3, "status": "delivered"}, existing)
        with patch("actions.db._connection", return_value=connection):
            result = create_return_ticket("1234567890", "尺寸不合适")
        self.assertFalse(result["created"])
        self.assertEqual(result["ticket"]["ticket_no"], "RET001")
        self.assertFalse(
            any("INSERT INTO after_sales_tickets" in sql for sql, _ in connection.fake_cursor.statements)
        )

    def test_address_change_rolls_back_when_phone_does_not_match(self) -> None:
        connection = _FakeConnection({"order_id": 4, "status": "paid", "phone": "13800000000"})
        with patch("actions.db._connection", return_value=connection):
            with self.assertRaises(BusinessRuleError):
                update_shipping_address("1234567893", "13900000000", "北京市朝阳区测试路 1 号")
        self.assertEqual(connection.rollbacks, 1)
        self.assertFalse(any(sql.startswith("UPDATE orders") for sql, _ in connection.fake_cursor.statements))

    def test_address_change_writes_order_and_history(self) -> None:
        connection = _FakeConnection({"order_id": 4, "status": "paid", "phone": "13800000000"})
        with patch("actions.db._connection", return_value=connection):
            result = update_shipping_address("1234567893", "13800000000", "北京市朝阳区测试路 1 号")
        self.assertEqual(result["order_no"], "1234567893")
        self.assertEqual(connection.commits, 1)
        self.assertTrue(any(sql.startswith("UPDATE orders") for sql, _ in connection.fake_cursor.statements))
        self.assertTrue(any("INSERT INTO order_status_history" in sql for sql, _ in connection.fake_cursor.statements))


class ChatRoutingTests(unittest.TestCase):
    def test_smalltalk_fallback_does_not_capture_business_questions(self) -> None:
        self.assertTrue(is_casual_smalltalk("你好，今天心情不错，随便聊聊"))
        self.assertFalse(is_casual_smalltalk("你好，发票怎么开"))
        self.assertFalse(is_casual_smalltalk("推荐一款降噪耳机"))


if __name__ == "__main__":
    unittest.main()
