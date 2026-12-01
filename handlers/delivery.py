"""
Approval + key delivery — ONE place used by auto-verify, owner buttons and /approval.

Every state change goes through models.transition_order() (atomic), so an order
can never be approved twice and two orders can never get the same key.
"""

import logging
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, Optional

from telegram.error import TelegramError

import models
import texts
from handlers.ui import btn
from telegram import InlineKeyboardMarkup

logger = logging.getLogger(__name__)


def _now():
    return datetime.now(timezone.utc)


def _menu_markup() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[btn("🏠 Main Menu", "menu_main")]])


async def safe_send(bot, chat_id: int, text: str, **kwargs) -> bool:
    """Send a message; never raise (user may have blocked the bot)."""
    try:
        await bot.send_message(chat_id=chat_id, text=text, parse_mode="HTML", **kwargs)
        return True
    except TelegramError as exc:
        logger.warning("Could not message %s: %s", chat_id, exc)
        return False


async def _deliver_key_to_order(bot, order: Dict[str, Any], source: str,
                                reapproved: bool = False) -> Optional[str]:
    """Claim a key for an APPROVED order and send it. Returns the key or None (no stock)."""
    key = await models.claim_available_key(order["product_id"], order["id"])
    if not key:
        return None
    await models.set_order_delivered_key(order["id"], key["key_value"])
    await models.update_order(order["order_code"], {"status": "DELIVERED", "delivered_at": _now()})
    fresh = await models.get_order_by_code(order["order_code"]) or order
    await safe_send(
        bot, order["user_id"],
        texts.delivered_user(fresh, key["key_value"], source, reapproved),
        reply_markup=_menu_markup(),
    )
    return key["key_value"]


async def approve_and_deliver(bot, code: str, *, source: str, from_statuses: Iterable[str],
                              extra_filter: Optional[dict] = None,
                              extra_fields: Optional[dict] = None,
                              reapproved: bool = False) -> Optional[Dict[str, Any]]:
    """
    Approve an order (atomic) and deliver a key if one is in stock.

    source = "auto" (bot verified the UTR) or "owner".
    Returns None if the order was NOT in an allowed state (nothing changed), else
    {"order": <order>, "key": <key or None>}.
    """
    fields = {
        "status": "APPROVED",
        "approval_source": source,
        "approved_at": _now(),
        "final_locked": True,
    }
    fields.update(extra_fields or {})
    order = await models.transition_order(code, from_statuses, fields, extra_filter)
    if not order:
        return None
    order = (await models._with_product_names([order]))[0]

    key = await _deliver_key_to_order(bot, order, source, reapproved)
    if key is None:
        await safe_send(bot, order["user_id"], texts.approved_no_stock_user(order, source),
                        reply_markup=_menu_markup())
    return {"order": order, "key": key}


async def reject_order(bot, code: str, *, from_statuses: Iterable[str],
                       extra_filter: Optional[dict] = None,
                       extra_fields: Optional[dict] = None) -> Optional[Dict[str, Any]]:
    """Reject an order (atomic) and tell the customer. Returns the updated order or None."""
    fields = {"status": "REJECTED", "rejected_at": _now()}
    fields.update(extra_fields or {})
    order = await models.transition_order(code, from_statuses, fields, extra_filter)
    if not order:
        return None
    order = (await models._with_product_names([order]))[0]
    await safe_send(bot, order["user_id"], texts.rejected_user(order), reply_markup=_menu_markup())
    return order


async def deliver_waiting_orders(bot, product_id: int) -> int:
    """After new keys are added: deliver them to APPROVED orders that were waiting (oldest first)."""
    delivered = 0
    for o in await models.get_waiting_key_orders(product_id):
        order = await models.get_order_by_code(o["order_code"])
        if not order:
            continue
        key = await _deliver_key_to_order(bot, order, order.get("approval_source") or "owner")
        if key is None:
            break  # stock finished
        delivered += 1
    return delivered
