"""Custom actions that query the e-commerce MySQL demo database."""

from __future__ import annotations

import logging
from typing import Any

from rasa_sdk import Action, Tracker
from rasa_sdk.executor import CollectingDispatcher

from .db import mysql_cursor

logger = logging.getLogger(__name__)

ORDER_STATUS_LABELS = {
    "pending_payment": "待付款",
    "paid": "已付款，待发货",
    "processing": "备货中",
    "shipped": "已发货",
    "delivered": "已签收",
    "completed": "已完成",
    "cancelled": "已取消",
    "refunding": "退款处理中",
    "refunded": "已退款",
}

SHIPMENT_STATUS_LABELS = {
    "created": "已创建",
    "picked_up": "已揽收",
    "in_transit": "运输中",
    "out_for_delivery": "派送中",
    "delivered": "已签收",
    "exception": "物流异常",
}

ORDER_DETAIL_SQL = """
    SELECT
        o.order_no,
        o.status,
        o.total_amount,
        o.created_at,
        o.paid_at,
        o.shipped_at,
        o.delivered_at,
        c.name AS customer_name,
        (
            SELECT GROUP_CONCAT(
                CONCAT(p.name, ' ×', oi.quantity)
                ORDER BY oi.order_item_id SEPARATOR '；'
            )
            FROM order_items oi
            JOIN products p ON p.product_id = oi.product_id
            WHERE oi.order_id = o.order_id
        ) AS items
    FROM orders o
    JOIN customers c ON c.customer_id = o.customer_id
    WHERE o.order_no = %s
"""


def _normalize_order_no(value: Any) -> str:
    """Remove spaces and separators that users often type around order numbers."""
    return "".join(ch for ch in str(value or "").strip() if ch.isalnum())


def _format_amount(value: Any) -> str:
    try:
        return f"{float(value):,.2f}"
    except (TypeError, ValueError):
        return "未知"


def _format_datetime(value: Any) -> str:
    if value is None:
        return "暂无"
    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%d %H:%M")
    return str(value)


def _order_status_label(status: Any) -> str:
    return ORDER_STATUS_LABELS.get(str(status or ""), str(status or "未知"))


def _order_status_note(status: str) -> str:
    notes = {
        "pending_payment": "请尽快完成支付，超时订单会自动取消。",
        "paid": "仓库正在安排发货，发货后可以继续查询物流。",
        "processing": "仓库正在备货，发货后可以继续查询物流。",
        "shipped": "包裹已经发出，你可以继续询问物流进度。",
        "delivered": "包裹已签收，如商品有问题可在售后时效内申请退换货。",
        "completed": "订单已完成，感谢你的购买。",
        "cancelled": "订单已取消，如已支付款项会按原支付方式退回。",
        "refunding": "退款正在处理中，请留意退款到账通知。",
        "refunded": "退款已完成，请留意银行或支付平台的到账通知。",
    }
    return notes.get(status, "")


class ActionQueryOrderStatus(Action):
    """Look up an order by order number and return its current status."""

    def name(self) -> str:
        return "action_query_order_status"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: dict[str, Any],
    ) -> list:
        order_no = _normalize_order_no(tracker.get_slot("order_id"))
        if not order_no:
            dispatcher.utter_message(text="请提供订单号（通常是 10-20 位数字），我来帮你查询。")
            return []

        try:
            with mysql_cursor() as cursor:
                cursor.execute(ORDER_DETAIL_SQL, (order_no,))
                order = cursor.fetchone()
        except Exception:  # noqa: BLE001
            logger.exception("Failed to query order %s", order_no)
            dispatcher.utter_message(text="订单查询服务暂时不可用，请稍后再试。")
            return []

        if not order:
            dispatcher.utter_message(
                text=f"没有查到订单号 {order_no}。请确认订单号是否正确，或联系人工客服核对。"
            )
            return []

        status = str(order["status"])
        lines = [
            f"订单 {order['order_no']} 当前状态：{_order_status_label(status)}",
            f"下单人：{order['customer_name']}",
            f"商品：{order.get('items') or '商品信息暂不可用'}",
            f"实付金额：¥{_format_amount(order['total_amount'])}",
            f"下单时间：{_format_datetime(order['created_at'])}",
        ]
        if order.get("paid_at"):
            lines.append(f"支付时间：{_format_datetime(order['paid_at'])}")
        if order.get("shipped_at"):
            lines.append(f"发货时间：{_format_datetime(order['shipped_at'])}")
        if order.get("delivered_at"):
            lines.append(f"签收时间：{_format_datetime(order['delivered_at'])}")

        note = _order_status_note(status)
        if note:
            lines.extend(["", note])

        dispatcher.utter_message(text="\n".join(lines))
        return []


SHIPMENT_SQL = """
    SELECT
        s.shipment_id,
        s.carrier,
        s.tracking_no,
        s.status,
        s.current_location,
        s.shipped_at,
        s.estimated_delivery,
        s.delivered_at,
        o.status AS order_status
    FROM shipments s
    JOIN orders o ON o.order_id = s.order_id
    WHERE o.order_no = %s
    ORDER BY s.shipped_at DESC
    LIMIT 1
"""

ORDER_STATUS_SQL = "SELECT status FROM orders WHERE order_no = %s"

SHIPMENT_EVENTS_SQL = """
    SELECT event_time, location, description
    FROM shipment_events
    WHERE shipment_id = %s
    ORDER BY event_time DESC
    LIMIT 5
"""


def _shipment_status_label(status: Any) -> str:
    return SHIPMENT_STATUS_LABELS.get(str(status or ""), str(status or "未知"))


class ActionQueryLogistics(Action):
    """Look up the latest shipment and recent tracking events for an order."""

    def name(self) -> str:
        return "action_query_logistics"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: dict[str, Any],
    ) -> list:
        order_no = _normalize_order_no(tracker.get_slot("order_id"))
        if not order_no:
            dispatcher.utter_message(text="请提供订单号（通常是 10-20 位数字），我来帮你查询物流。")
            return []

        try:
            with mysql_cursor() as cursor:
                cursor.execute(SHIPMENT_SQL, (order_no,))
                shipment = cursor.fetchone()

                if not shipment:
                    cursor.execute(ORDER_STATUS_SQL, (order_no,))
                    order = cursor.fetchone()
                    events = []
                else:
                    order = None
                    cursor.execute(SHIPMENT_EVENTS_SQL, (shipment["shipment_id"],))
                    events = cursor.fetchall()
        except Exception:  # noqa: BLE001
            logger.exception("Failed to query logistics for order %s", order_no)
            dispatcher.utter_message(text="物流查询服务暂时不可用，请稍后再试。")
            return []

        if not shipment and not order:
            dispatcher.utter_message(
                text=f"没有查到订单号 {order_no}。请确认订单号是否正确，或联系人工客服核对。"
            )
            return []

        if not shipment:
            status = str(order["status"])
            status_label = _order_status_label(status)
            if status in {"cancelled", "refunded"}:
                message = f"订单 {order_no} 当前状态：{status_label}，没有物流信息。"
            elif status == "pending_payment":
                message = (
                    f"订单 {order_no} 当前状态：{status_label}，还没有物流信息。"
                    "请完成支付后等待商家发货。"
                )
            elif status in {"delivered", "completed"}:
                message = (
                    f"订单 {order_no} 当前状态：{status_label}，"
                    "但系统暂未查到物流单，请联系人工客服核对。"
                )
            else:
                message = (
                    f"订单 {order_no} 还没有物流信息，当前订单状态：{status_label}。"
                    "发货后可以再来查询物流轨迹。"
                )
            dispatcher.utter_message(text=message)
            return []

        lines = [
            f"订单 {order_no} 的物流信息：",
            f"承运商：{shipment['carrier']}",
            f"运单号：{shipment['tracking_no']}",
            f"物流状态：{_shipment_status_label(shipment['status'])}",
            f"当前位置：{shipment.get('current_location') or '暂无'}",
            f"发货时间：{_format_datetime(shipment.get('shipped_at'))}",
            f"预计送达：{_format_datetime(shipment.get('estimated_delivery'))}",
        ]
        if shipment.get("delivered_at"):
            lines.append(f"签收时间：{_format_datetime(shipment['delivered_at'])}")

        lines.extend(["", "最新轨迹："])
        if events:
            for event in events:
                lines.append(
                    f"- {_format_datetime(event['event_time'])} "
                    f"{event.get('location') or '未知地点'}：{event['description']}"
                )
        else:
            lines.append("- 暂无物流轨迹")

        dispatcher.utter_message(text="\n".join(lines))
        return []
