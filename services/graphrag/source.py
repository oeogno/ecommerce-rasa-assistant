"""Read the business entities that will be projected into Neo4j."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import pymysql
from pymysql.cursors import DictCursor


CUSTOMERS_SQL = """
    SELECT customer_id, name, phone, member_level, created_at
    FROM customers ORDER BY customer_id
"""

PRODUCTS_SQL = """
    SELECT product_id, sku, name, category, price, description, created_at
    FROM products ORDER BY product_id
"""

ORDERS_SQL = """
    SELECT o.order_id, o.order_no, o.customer_id, o.status, o.total_amount,
           o.payment_method, o.shipping_address, o.created_at, o.paid_at,
           o.shipped_at, o.delivered_at, c.name AS customer_name
    FROM orders o JOIN customers c ON c.customer_id = o.customer_id
    ORDER BY o.order_id
"""

ORDER_ITEMS_SQL = """
    SELECT oi.order_item_id, o.order_no, oi.product_id, oi.quantity,
           oi.unit_price, oi.subtotal
    FROM order_items oi JOIN orders o ON o.order_id = oi.order_id
    ORDER BY oi.order_item_id
"""

SHIPMENTS_SQL = """
    SELECT s.shipment_id, o.order_no, s.carrier, s.tracking_no, s.status,
           s.current_location, s.shipped_at, s.estimated_delivery,
           s.delivered_at, s.updated_at
    FROM shipments s JOIN orders o ON o.order_id = s.order_id
    ORDER BY s.shipment_id
"""

SHIPMENT_EVENTS_SQL = """
    SELECT e.event_id, e.shipment_id, e.event_time, e.location, e.description
    FROM shipment_events e ORDER BY e.shipment_id, e.event_time, e.event_id
"""

TICKETS_SQL = """
    SELECT t.ticket_id, t.ticket_no, o.order_no, t.type, t.status, t.reason,
           t.created_at, t.resolved_at
    FROM after_sales_tickets t JOIN orders o ON o.order_id = t.order_id
    ORDER BY t.ticket_id
"""

STATUS_HISTORY_SQL = """
    SELECT h.history_id, o.order_no, h.status, h.note, h.created_at
    FROM order_status_history h JOIN orders o ON o.order_id = h.order_id
    ORDER BY h.order_id, h.created_at, h.history_id
"""


@dataclass(frozen=True)
class BusinessData:
    customers: list[dict[str, Any]]
    products: list[dict[str, Any]]
    orders: list[dict[str, Any]]
    order_items: list[dict[str, Any]]
    shipments: list[dict[str, Any]]
    shipment_events: list[dict[str, Any]]
    tickets: list[dict[str, Any]]
    status_history: list[dict[str, Any]]


def _clean_value(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


def _clean_row(row: dict[str, Any]) -> dict[str, Any]:
    return {key: _clean_value(value) for key, value in row.items()}


def _mask_phone(phone: str) -> str:
    if not phone:
        return ""
    if len(phone) <= 7:
        return phone[:3] + "*" * max(len(phone) - 3, 0)
    return f"{phone[:3]}****{phone[-4:]}"


def fetch_business_data() -> BusinessData:
    connection = pymysql.connect(
        host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        port=int(os.getenv("MYSQL_PORT", "3307")),
        user=os.getenv("MYSQL_USER", ""),
        password=os.getenv("MYSQL_PASSWORD", ""),
        database=os.getenv("MYSQL_DATABASE", "ecommerce_cs"),
        charset="utf8mb4",
        cursorclass=DictCursor,
        connect_timeout=10,
        autocommit=True,
    )
    try:
        with connection.cursor() as cursor:
            def fetch(sql: str) -> list[dict[str, Any]]:
                cursor.execute(sql)
                return [_clean_row(row) for row in cursor.fetchall()]

            customers = fetch(CUSTOMERS_SQL)
            for customer in customers:
                customer["phone_masked"] = _mask_phone(str(customer.pop("phone", "")))
            return BusinessData(
                customers=customers,
                products=fetch(PRODUCTS_SQL),
                orders=fetch(ORDERS_SQL),
                order_items=fetch(ORDER_ITEMS_SQL),
                shipments=fetch(SHIPMENTS_SQL),
                shipment_events=fetch(SHIPMENT_EVENTS_SQL),
                tickets=fetch(TICKETS_SQL),
                status_history=fetch(STATUS_HISTORY_SQL),
            )
    finally:
        connection.close()
