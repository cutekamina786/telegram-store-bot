"""
Payment proof flow:   I Have Paid -> UTR (auto verify, 2 tries) -> screenshot -> result

  Auto Verify: Yes ✅ -> order approved + key delivered automatically
  Auto Verify: No  ❌ -> owner gets UTR + screenshot (forwarded) with Approval / Reject buttons
"""

import asyncio
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

from telegram import Update, InlineKeyboardMarkup
from telegram.error import TelegramError
from telegram.ext import ContextTypes

import config
import models
import plans as plans_mod
import texts
import verifier
from config import ADMIN_CHAT_ID
from handlers import delivery
from handlers.ui import btn

logger = logging.getLogger(__name__)

_UTR_RE = re.compile(r"^[0-9]{12}$")
_locks: dict = {}                 # one lock per order (no double-processing)
_last_admin_alert = {"t": 0.0}    # cool-down for "BharatPe API problem" alerts
_ALERT_COOLDOWN = 30 * 60
_PAYMENT_GRACE = timedelta(minutes=15)   # accept payments made a little before the order was created


def _lock(code: str) -> asyncio.Lock:
    return _locks.setdefault(code, asyncio.Lock())


def _now():
    return datetime.now(timezone.utc)


async def _alert_admin_once(bot, text: str) -> None:
    if time.time() - _last_admin_alert["t"] < _ALERT_COOLDOWN:
        return
    _last_admin_alert["t"] = time.time()
    await delivery.safe_send(bot, ADMIN_CHAT_ID, text)


# ═════════════════════════════════════════════════════════════════════════════
# Entry points (called from handlers/router.py)
# ═════════════════════════════════════════════════════════════════════════════

async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE, order: dict) -> None:
    if order["status"] == "AWAIT_UTR":
        await _handle_utr(update, context, order["order_code"])
    elif order["status"] == "AWAIT_SS":
        await update.message.reply_text(texts.ONLY_IMAGE_TEXT, parse_mode="HTML")


async def handle_media(update: Update, context: ContextTypes.DEFAULT_TYPE, order: dict) -> None:
    msg = update.message
    if order["status"] == "AWAIT_UTR":
        await msg.reply_text(texts.NEED_UTR_FIRST_TEXT, parse_mode="HTML")
        return

    file_id, kind = None, None
    if msg.photo:
        file_id, kind = msg.photo[-1].file_id, "photo"
    elif msg.document and (msg.document.mime_type or "").lower().startswith("image/"):
        file_id, kind = msg.document.file_id, "document"

    if not file_id:   # text / video / sticker / pdf / any other file
        await msg.reply_text(texts.ONLY_IMAGE_TEXT, parse_mode="HTML")
        return

    await _finalize(update, context, order["order_code"], file_id, kind)


# ═════════════════════════════════════════════════════════════════════════════
# Step 1 — UTR + auto verification
# ═════════════════════════════════════════════════════════════════════════════

async def _handle_utr(update: Update, context: ContextTypes.DEFAULT_TYPE, code: str) -> None:
    msg = update.message
    bot = context.bot
    raw = (msg.text or "").strip()
    utr = re.sub(r"[\s\-]", "", raw).upper()

    async with _lock(code):
        order = await models.get_order_by_code(code)
        if not order or order["status"] != "AWAIT_UTR":
            return

        # ── Not a 12-digit UTR? ask again (after 3 bad tries, accept it as a manual reference)
        if not _UTR_RE.match(utr):
            errors = int(order.get("utr_format_errors", 0)) + 1
            await models.update_order(code, {"utr_format_errors": errors})
            if errors < 3 or len(utr) < 6:
                await msg.reply_text(texts.utr_bad_format(min(errors, 3)), parse_mode="HTML")
                return
            await _go_to_screenshot(update, bot, code, utr[:40], msg.message_id, auto=False,
                                    note="We could not read a 12-digit UTR from your message.")
            return

        # ── Auto verification disabled -> manual path
        if not verifier.is_enabled():
            await _go_to_screenshot(update, bot, code, utr, msg.message_id, auto=False)
            return

        # ── Auto verify
        status_msg = await msg.reply_text(texts.verifying_text(), parse_mode="HTML")
        not_before = (order.get("created_at") or _now())
        if not_before.tzinfo is None:
            not_before = not_before.replace(tzinfo=timezone.utc)
        result = await verifier.verify_utr(utr, order["total_price"], not_before - _PAYMENT_GRACE)

        attempts = int(order.get("utr_attempts", 0)) + 1
        await models.update_order(
            code, {"utr_attempts": attempts},
            push={"utr_history": {"utr": utr, "result": result.status, "at": _now()}},
        )

        if result.status == verifier.API_ERROR:
            # Our problem, not the customer's -> go to manual approval without using an attempt
            logger.error("Auto verify unavailable: %s", result.detail)
            await _alert_admin_once(
                bot,
                "⚠️ <b>Auto-verify problem</b>\n"
                f"BharatPe API error: <code>{texts.esc(result.detail)}</code>\n"
                "New orders are going to <b>manual approval</b> until this is fixed "
                "(check BHARATPE_TOKEN / BHARATPE_COOKIE).",
            )
            await _safe_edit(status_msg, "")
            await _go_to_screenshot(update, bot, code, utr, msg.message_id, auto=False)
            return

        if result.ok:
            claimed, other = await models.claim_utr(utr, code)
            if claimed:
                await models.update_order(code, {
                    "utr": utr, "utr_msg_id": msg.message_id, "auto_verified": True,
                    "verify_vpa": result.payer_vpa,
                    "verify_paid_at": result.paid_at, "verify_amount": result.amount,
                })
                await _safe_edit(status_msg, "")
                await _go_to_screenshot(update, bot, code, utr, msg.message_id, auto=True, already_saved=True)
                return
            reason = "This UTR was already used for another order."
            await models.update_order(code, {"dup_utr_of": other})
        elif result.status == verifier.AMOUNT_MISMATCH:
            reason = "A payment with this UTR was found, but the amount does not match the product price."
        elif result.status == verifier.OLD_TXN:
            reason = "This payment is older than your order, so it cannot be used for it."
        else:
            reason = "We could not find a payment with this UTR yet."

        if attempts >= config.AUTO_VERIFY_MAX_ATTEMPTS:
            await _safe_edit(status_msg, "")
            await _go_to_screenshot(update, bot, code, utr, msg.message_id, auto=False,
                                    note="Automatic verification could not confirm your payment.")
        else:
            await _safe_edit(status_msg, texts.verify_failed_retry(attempts, config.AUTO_VERIFY_MAX_ATTEMPTS, reason))


async def _safe_edit(message, text: str) -> None:
    """Edit the 'verifying…' message; if text is empty just delete it."""
    try:
        if text:
            await message.edit_text(text, parse_mode="HTML")
        else:
            await message.delete()
    except TelegramError:
        pass


async def _go_to_screenshot(update: Update, bot, code: str, utr: str, utr_msg_id: int,
                            auto: bool, note: str = "", already_saved: bool = False) -> None:
    """Move the order to the screenshot step and ask for the screenshot."""
    fields = {"status": "AWAIT_SS", "utr": utr, "utr_msg_id": utr_msg_id}
    if not already_saved:
        fields["auto_verified"] = False
    order = await models.transition_order(code, ["AWAIT_UTR"], fields)
    if not order:
        return
    await update.effective_chat.send_message(texts.ask_screenshot(auto, note), parse_mode="HTML")


# ═════════════════════════════════════════════════════════════════════════════
# Step 2 — screenshot -> approve automatically or send to the owner
# ═════════════════════════════════════════════════════════════════════════════

async def _finalize(update: Update, context: ContextTypes.DEFAULT_TYPE, code: str,
                    file_id: str, kind: str) -> None:
    msg = update.message
    bot = context.bot

    async with _lock(code):
        order = await models.get_order_by_code(code)
        if not order or order["status"] != "AWAIT_SS":
            return

        proof = {
            "payment_proof_file_id": file_id, "ss_msg_id": msg.message_id,
            "ss_kind": kind, "proof_at": _now(),
        }

        # ── Auto verified -> approve + deliver now
        if order.get("auto_verified"):
            res = await delivery.approve_and_deliver(
                bot, code, source="auto", from_statuses=["AWAIT_SS"], extra_fields=proof,
            )
            if res:
                await _notify_owner(bot, res["order"], needs_action=False, key=res["key"])
            _locks.pop(code, None)
            return

        # ── Manual approval needed
        order = await models.transition_order(
            code, ["AWAIT_SS"], {**proof, "status": "PENDING", "sent_to_owner_at": _now()},
        )
        if not order:
            return
        order = (await models._with_product_names([order]))[0]

    await msg.reply_text(
        texts.manual_pending_user(order), parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([[btn("🏠 Main Menu", "menu_main")]]),
    )
    await _notify_owner(bot, order, needs_action=True)
    _locks.pop(code, None)


# ═════════════════════════════════════════════════════════════════════════════
# Owner notification
# ═════════════════════════════════════════════════════════════════════════════

_INLINE_ITEMS_MAX = 6   # more products than this -> the list is sent as separate message(s)


def _product_section(order: dict) -> list:
    items = plans_mod.order_items(order)
    if len(items) == 1:
        it = items[0]
        return [f"📦 Product: <b>{texts.esc(it.get('product_name'))}</b> "
                f"(ID: <code>{texts.esc(it.get('product_code') or it.get('product_id'))}</code>)"]
    head = [f"📦 Order type: <b>{texts.esc(order.get('plan_label'))}</b> — {len(items)} products"]
    if len(items) <= _INLINE_ITEMS_MAX:
        return head + texts.items_lines(order)
    return head + ["📋 Full product list is in the message above ⬆️"]


def owner_summary(order: dict, headline: str, key: Optional[str] = None) -> str:
    uname = order.get("username")
    handle = f"@{texts.esc(uname)}" if uname and uname != "N/A" else "no username"
    lines = [
        texts.auto_verify_line(order),
        "",
        headline,
        "",
        f"🧾 Order No: <b>#{order['id']}</b>",
        f"🆔 Order ID: <code>{texts.esc(order['order_code'])}</code>",
        *_product_section(order),
        f"💰 Amount: <b>{texts.money(order['total_price'])}</b>",
        *([f"🏷️ Coupon: <code>{texts.esc(order['coupon'].get('code'))}</code> ({texts.esc(order['coupon'].get('label'))} off, "
           f"saved {texts.money(order['coupon'].get('discount_amount', 0))})"] if order.get("coupon") else []),
        f"🔢 UTR / Txn ID: <code>{texts.esc(order.get('utr') or '-')}</code>",
        f"👤 Customer: {texts.esc(order.get('first_name'))} ({handle})",
        f"🆔 User ID: <code>{order['user_id']}</code>",
        f"🕐 Tapped “I Have Paid”: {texts.fmt_time(order.get('submitted_at'))}",
        f"📸 Screenshot sent: {texts.fmt_time(order.get('proof_at'))}",
    ]
    if order.get("auto_verified"):
        lines.append(f"✅ Verified payer: {texts.esc(order.get('verify_vpa') or 'N/A')}")
    attempts = order.get("utr_attempts", 0)
    if attempts:
        lines.append(f"🔁 Auto-verify attempts: {attempts}/{config.AUTO_VERIFY_MAX_ATTEMPTS}")
    if order.get("dup_utr_of"):
        lines.append(f"⚠️ <b>This UTR was already used on order</b> <code>{texts.esc(order['dup_utr_of'])}</code>")
    if key and not plans_mod.is_multi(order):
        lines += ["", f"🔑 Delivered key: <code>{texts.esc(texts.short_key(key))}</code>"]
    elif key:
        lines += ["", "🔑 All keys were delivered to the customer."]
    return "\n".join(lines)


async def _notify_owner(bot, order: dict, needs_action: bool, key: Optional[str] = None) -> None:
    """Forward the customer's UTR message + screenshot, then the details (with buttons if needed)."""
    uid = order["user_id"]

    # 1) forwarded UTR message  2) forwarded screenshot  (with the "Forwarded from" tag)
    for msg_id in (order.get("utr_msg_id"), order.get("ss_msg_id")):
        if not msg_id:
            continue
        try:
            await bot.forward_message(chat_id=ADMIN_CHAT_ID, from_chat_id=uid, message_id=msg_id)
        except TelegramError as exc:
            logger.warning("forward failed (%s) -> sending file directly", exc)
            if msg_id == order.get("ss_msg_id") and order.get("payment_proof_file_id"):
                try:
                    if order.get("ss_kind") == "document":
                        await bot.send_document(ADMIN_CHAT_ID, order["payment_proof_file_id"])
                    else:
                        await bot.send_photo(ADMIN_CHAT_ID, order["payment_proof_file_id"])
                except TelegramError:
                    pass

    # Long product list (e.g. All Select) -> separate message(s) BEFORE the summary
    if len(plans_mod.order_items(order)) > _INLINE_ITEMS_MAX:
        lines = texts.items_lines(order)
        for i, chunk in enumerate(plans_mod.chunk_lines(lines, limit=3500)):
            title = (f"📋 <b>Products in order</b> <code>{texts.esc(order['order_code'])}</code>\n\n"
                     if i == 0 else "")
            await delivery.safe_send(bot, ADMIN_CHAT_ID, title + chunk)

    if needs_action:
        headline = "🔔 <b>NEW ORDER — manual approval needed</b>"
        markup = InlineKeyboardMarkup([[
            btn("Approval ✅", f"approve_{order['order_code']}", "success"),
            btn("Reject ❌", f"reject_{order['order_code']}", "danger"),
        ]])
    else:
        headline = "✅ <b>NEW ORDER — approved automatically</b>"
        markup = None

    await delivery.safe_send(bot, ADMIN_CHAT_ID, owner_summary(order, headline, key), reply_markup=markup)
