"""MySQL access helpers for custom actions."""

from __future__ import annotations

import os
import re
import secrets
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Iterator

import pymysql
from pymysql.cursors import DictCursor


def _connection(autocommit: bool = True) -> pymysql.connections.Connection:
    return pymysql.connect(
        host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        port=int(os.getenv("MYSQL_PORT", "3307")),
        user=os.getenv("MYSQL_USER", ""),
        password=os.getenv("MYSQL_PASSWORD", ""),
        database=os.getenv("MYSQL_DATABASE", "ecommerce_cs"),
        charset="utf8mb4",
        cursorclass=DictCursor,
        autocommit=autocommit,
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


class BusinessRuleError(ValueError):
    """A safe, user-facing business validation error."""


def _validate_order_no(order_no: str) -> str:
    normalized = re.sub(r"[^0-9]", "", str(order_no or ""))
    if not re.fullmatch(r"\d{6,32}", normalized):
        raise BusinessRuleError("请提供有效的 6～32 位纯数字订单号。")
    return normalized


def create_return_ticket(order_no: str, reason: str) -> dict[str, Any]:
    order_no = _validate_order_no(order_no)
    reason = str(reason or "").strip()
    if not 2 <= len(reason) <= 255:
        raise BusinessRuleError("请具体说明退货原因，长度需在 2～255 个字符之间。")

    connection = _connection(autocommit=False)
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT order_id, status FROM orders WHERE order_no = %s FOR UPDATE", (order_no,))
            order = cursor.fetchone()
            if not order:
                raise BusinessRuleError("没有找到该订单，请核对订单号。")
            if order["status"] in {"cancelled", "refunded", "pending_payment"}:
                labels = {"cancelled": "已取消", "refunded": "已退款", "pending_payment": "待付款"}
                raise BusinessRuleError(f"订单当前状态为 {labels[order['status']]}，暂不能申请退货。")

            cursor.execute(
                """
                SELECT ticket_no, type, status, reason, created_at
                FROM after_sales_tickets
                WHERE order_id = %s AND type = 'return'
                  AND status NOT IN ('completed', 'rejected', 'closed')
                ORDER BY created_at DESC LIMIT 1
                """,
                (order["order_id"],),
            )
            existing = cursor.fetchone()
            if existing:
                connection.commit()
                return {"created": False, "ticket": existing}

            ticket_no = f"RET{datetime.now():%Y%m%d%H%M%S}{secrets.randbelow(9000) + 1000}"
            cursor.execute(
                """
                INSERT INTO after_sales_tickets (ticket_no, order_id, type, status, reason)
                VALUES (%s, %s, 'return', 'pending_review', %s)
                """,
                (ticket_no, order["order_id"], reason),
            )
            connection.commit()
            return {
                "created": True,
                "ticket": {
                    "ticket_no": ticket_no,
                    "type": "return",
                    "status": "pending_review",
                    "reason": reason,
                },
            }
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def update_shipping_address(order_no: str, phone: str, new_address: str) -> dict[str, Any]:
    order_no = _validate_order_no(order_no)
    phone = re.sub(r"\D", "", str(phone or ""))
    new_address = str(new_address or "").strip()
    if not re.fullmatch(r"1\d{10}", phone):
        raise BusinessRuleError("请提供下单时使用的 11 位手机号进行核验。")
    if not 5 <= len(new_address) <= 255:
        raise BusinessRuleError("请提供完整的新收货地址，长度需在 5～255 个字符之间。")

    connection = _connection(autocommit=False)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT o.order_id, o.status, c.phone
                FROM orders o
                JOIN customers c ON c.customer_id = o.customer_id
                WHERE o.order_no = %s
                FOR UPDATE
                """,
                (order_no,),
            )
            order = cursor.fetchone()
            if not order:
                raise BusinessRuleError("没有找到该订单，请核对订单号。")
            if order["phone"] != phone:
                raise BusinessRuleError("手机号与订单预留信息不一致，未修改地址。")
            if order["status"] not in {"pending_payment", "paid", "processing"}:
                raise BusinessRuleError("订单已发货或已结束，不能在线修改收货地址，请联系人工客服。")

            cursor.execute(
                "UPDATE orders SET shipping_address = %s WHERE order_no = %s",
                (new_address, order_no),
            )
            cursor.execute(
                """
                INSERT INTO order_status_history (order_id, status, note)
                VALUES (%s, %s, '手机号核验通过，修改收货地址')
                """,
                (order["order_id"], order["status"]),
            )
            connection.commit()
            return {"order_no": order_no, "shipping_address": new_address}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
