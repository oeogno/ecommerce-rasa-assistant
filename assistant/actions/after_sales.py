"""Task actions for after-sales requests and shipping-address changes."""

from __future__ import annotations

import logging
from typing import Any

from rasa_sdk import Action, Tracker
from rasa_sdk.executor import CollectingDispatcher

from .actions import _normalize_order_no
from .db import BusinessRuleError, create_return_ticket, update_shipping_address

logger = logging.getLogger(__name__)

_TICKET_STATUS_LABELS = {
    "pending_review": "待审核",
    "processing": "处理中",
    "approved": "已审核",
    "completed": "已完成",
    "rejected": "已拒绝",
    "closed": "已关闭",
}


def _ticket_status_label(status: Any) -> str:
    return _TICKET_STATUS_LABELS.get(str(status or ""), str(status or "未知"))


class ActionCreateReturnRequest(Action):
    def name(self) -> str:
        return "action_create_return_request"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: dict[str, Any],
    ) -> list:
        order_no = _normalize_order_no(tracker.get_slot("order_id"))
        reason = str(tracker.get_slot("return_reason") or "").strip()
        try:
            result = create_return_ticket(order_no, reason)
        except BusinessRuleError as exc:
            dispatcher.utter_message(text=str(exc))
            return []
        except Exception:  # noqa: BLE001
            logger.exception("Failed to create return ticket")
            dispatcher.utter_message(text="退货工单暂时创建失败，请稍后重试或联系人工客服。")
            return []

        ticket = result["ticket"]
        if result["created"]:
            dispatcher.utter_message(
                text=(
                    f"退货工单已创建。工单号：{ticket['ticket_no']}；"
                    f"当前状态：{_ticket_status_label(ticket['status'])}。请保留商品及相关凭证，等待审核结果。"
                )
            )
        else:
            dispatcher.utter_message(
                text=(
                    f"该订单已有处理中的退货工单：{ticket['ticket_no']}，"
                    f"当前状态：{_ticket_status_label(ticket['status'])}，无需重复申请。"
                )
            )
        return []


class ActionUpdateShippingAddress(Action):
    def name(self) -> str:
        return "action_update_shipping_address"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: dict[str, Any],
    ) -> list:
        order_no = _normalize_order_no(tracker.get_slot("order_id"))
        phone = str(tracker.get_slot("customer_phone") or "")
        address = str(tracker.get_slot("new_shipping_address") or "")
        try:
            result = update_shipping_address(order_no, phone, address)
        except BusinessRuleError as exc:
            dispatcher.utter_message(text=str(exc))
            return []
        except Exception:  # noqa: BLE001
            logger.exception("Failed to update shipping address")
            dispatcher.utter_message(text="地址暂时修改失败，请稍后重试或联系人工客服。")
            return []

        dispatcher.utter_message(
            text=f"订单 {result['order_no']} 的收货地址已核验并修改为：{result['shipping_address']}"
        )
        return []
