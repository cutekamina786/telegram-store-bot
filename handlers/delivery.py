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
import plans as plans_mod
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


async def send_messages(bot, chat_id: int, messages, reply_markup=None) -> None:
    """Send several messages in order; the buttons go under the last one."""
    for i, text in enumerate(messages):
        last = i == len(messages) - 1
        await safe_send(bot, chat_id, text, reply_markup=reply_markup if last else None)


_MEDIA_SENDERS = {
    "photo": ("send_photo", "photo"), "video": ("send_video", "video"),
    "document": ("send_document", "document"), "audio": ("send_audio", "audio"),
    "voice": ("send_voice", "voice"), "animation": ("send_animation", "animation"),
    "video_note": ("send_video_note", "video_note"), "sticker": ("send_sticker", "sticker"),
}


async def send_key_media(bot, chat_id: int, media: Dict[str, Any], label: Optional[str] = None,
                         reply_markup=None) -> bool:
    """Send one stored media key (photo / video / file ...) to a customer. Never raises."""
    spec = _MEDIA_SENDERS.get((media or {}).get("type"))
    if not spec or not media.get("file_id"):
        return False
    method, arg = spec
    owner_caption = media.get("caption") or ""
    caption = (f"📦 <b>{texts.esc(label)}</b>\n\n" if label else "") + texts.esc(owner_caption)
    caption = caption.strip()
    extra_text = None
    if len(caption) > 1000 or media["type"] in ("sticker", "video_note"):
        extra_text, caption = caption, ""
    try:
        kwargs = {"chat_id": chat_id, arg: media["file_id"]}
        if caption and media["type"] not in ("sticker", "video_note"):
            kwargs.update(caption=caption, parse_mode="HTML")
        if reply_markup is not None and not extra_text:
            kwargs["reply_markup"] = reply_markup
        await getattr(bot, method)(**kwargs)
    except TelegramError as exc:
        logger.warning("Could not send key media to %s: %s", chat_id, exc)
        return False
    if extra_text:
        await safe_send(bot, chat_id, extra_text, reply_markup=reply_markup)
    return True


async def send_order_media(bot, chat_id: int, order: Dict[str, Any], only_indexes=None,
                           reply_markup=None) -> None:
    """Send the media keys (photo / video / file ...) of an order's delivered items."""
    items = plans_mod.order_items(order)
    multi = len(items) > 1
    todo = [i for i, it in enumerate(items)
            if it.get("key_media") and (only_indexes is None or i in only_indexes)]
    for n, i in enumerate(todo):
        last = n == len(todo) - 1
        await send_key_media(bot, chat_id, items[i]["key_media"],
                             label=items[i].get("product_name") if multi else None,
                             reply_markup=reply_markup if last else None)


async def _deliver_key_to_order(bot, order: Dict[str, Any], source: str,
                                reapproved: bool = False) -> bool:
    """
    Give every product of an APPROVED order its key (one key per product, taken
    atomically from stock). Products without stock stay waiting.
    Returns True when the WHOLE order is delivered.
    """
    order = await models.ensure_items(order)
    items = order["items"]
    delivered_now = []
    for i, it in enumerate(items):
        if it.get("key"):
            continue
        key = await models.claim_available_key(it["product_id"], order["id"])
        if not key:
            continue            # no stock for this product right now
        media = None
        if key.get("key_type") and key["key_type"] != "text" and key.get("file_id"):
            media = {"type": key["key_type"], "file_id": key["file_id"],
                     "caption": key.get("caption"), "file_name": key.get("file_name")}
        await models.set_item_key(order["order_code"], i, key["key_value"], media)
        it["key"] = key["key_value"]
        if media:
            it["key_media"] = media
        delivered_now.append(i)

    if not delivered_now:
        return False

    complete = all(it.get("key") for it in items)
    fields = {"delivered_key": "\n".join(it["key"] for it in items if it.get("key"))}
    if complete:
        fields.update({"status": "DELIVERED", "delivered_at": _now()})
    await models.update_order(order["order_code"], fields)

    fresh = await models.get_order_by_code(order["order_code"]) or order
    await send_messages(
        bot, order["user_id"],
        texts.delivered_messages(fresh, source, reapproved, only_indexes=delivered_now),
        reply_markup=None if any(items[i].get("key_media") for i in delivered_now) else _menu_markup(),
    )
    await send_order_media(bot, order["user_id"], {**fresh, "items": items}, only_indexes=delivered_now,
                           reply_markup=_menu_markup())
    return complete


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

    complete = await _deliver_key_to_order(bot, order, source, reapproved)
    fresh = await models.get_order_by_code(order["order_code"]) or order
    if not complete and not any(it.get("key") for it in plans_mod.order_items(fresh)):
        # nothing could be delivered (no stock at all) -> tell the customer it is being prepared
        await safe_send(bot, order["user_id"], texts.approved_no_stock_user(order, source),
                        reply_markup=_menu_markup())
    # "key" is kept in the result for the owner message: True/None style flag + text
    return {"order": fresh, "key": fresh.get("delivered_key") if complete else None, "complete": complete}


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
        before = sum(1 for it in plans_mod.order_items(order) if it.get("key"))
        await _deliver_key_to_order(bot, order, order.get("approval_source") or "owner")
        fresh = await models.get_order_by_code(o["order_code"])
        after = sum(1 for it in plans_mod.order_items(fresh) if it.get("key")) if fresh else before
        if after > before:
            delivered += 1
        elif await models.get_stock_count(product_id) == 0:
            break  # stock finished
    return delivered
