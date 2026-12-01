"""Owner (admin) handlers — approvals, status, products, payment settings."""

import io
import logging
import re
from datetime import datetime, timezone

from telegram import Update, InlineKeyboardMarkup
from telegram.error import TelegramError
from telegram.ext import ContextTypes

import config
import models
import qrtools
import texts
import verifier
from config import ADMIN_CHAT_ID
from handlers import delivery
from handlers.ui import btn

logger = logging.getLogger(__name__)

_UPI_RE = re.compile(r"^[A-Za-z0-9._\-]{2,64}@[A-Za-z][A-Za-z0-9.\-]{1,32}$")
_NOT_ACTED = {"owner_actions": {"$not": {"$gt": 0}}, "final_locked": {"$ne": True}}
_NOT_LOCKED = {"final_locked": {"$ne": True}}


# ── Helpers ──────────────────────────────────────────────────────────────────

def _now():
    return datetime.now(timezone.utc)


def _is_admin(update: Update) -> bool:
    return bool(update.effective_user) and update.effective_user.id == ADMIN_CHAT_ID


async def _deny(update: Update) -> None:
    if update.callback_query:
        await update.callback_query.answer("⛔ Unauthorized", show_alert=True)
    elif update.message:
        await update.message.reply_text(
            "⛔ <b>Unauthorized</b>\n\nThis action is restricted to the owner.", parse_mode="HTML"
        )


def _raw_args(update: Update) -> str:
    """Text after the command, exactly as typed (keeps spaces, emoji, '|')."""
    parts = (update.message.text or "").split(None, 1)
    return parts[1].strip() if len(parts) > 1 else ""


async def _append_edit(query, line: str) -> None:
    """Keep the original owner message and add the decision line under it (buttons removed)."""
    base = query.message.text_html if query.message and query.message.text else ""
    try:
        await query.edit_message_text(
            (base + "\n\n" if base else "") + line, parse_mode="HTML", reply_markup=None
        )
    except TelegramError as exc:
        logger.warning("edit failed: %s", exc)


def _parse_price(text: str):
    cleaned = (text or "").replace("₹", "").replace(",", "").replace("/-", "").strip()
    try:
        value = float(cleaned)
    except ValueError:
        return None
    if value <= 0 or value > 1_000_000:
        return None
    return value


# ═════════════════════════════════════════════════════════════════════════════
# Orders — first decision (buttons under the order in the owner's DM)
# ═════════════════════════════════════════════════════════════════════════════

async def approve_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`approve_{id}` — Approval ✅ (first action; only for PENDING orders)."""
    query = update.callback_query
    if not _is_admin(update):
        await _deny(update)
        return
    await query.answer()

    order = await models.get_order_by_ref(query.data.split("_", 1)[1])
    if not order:
        await _append_edit(query, "⚠️ Order not found.")
        return

    res = await delivery.approve_and_deliver(
        context.bot, order["order_code"], source="owner", from_statuses=["PENDING"],
        extra_filter=_NOT_ACTED, extra_fields={"owner_actions": 1, "decided_at": _now()},
    )
    if not res:
        await _append_edit(query, _already_text(order))
        return

    tail = "🔑 Key delivered to the customer." if res["key"] else \
        "⚠️ No keys in stock — add keys with /addkeys (waiting orders are delivered automatically) or use /sendkey."
    await _append_edit(query, f"✅ <b>APPROVED</b>\n{tail}")


async def reject_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`reject_{id}` — Reject ❌ (first action; only for PENDING orders)."""
    query = update.callback_query
    if not _is_admin(update):
        await _deny(update)
        return
    await query.answer()

    order = await models.get_order_by_ref(query.data.split("_", 1)[1])
    if not order:
        await _append_edit(query, "⚠️ Order not found.")
        return

    done = await delivery.reject_order(
        context.bot, order["order_code"], from_statuses=["PENDING"], extra_filter=_NOT_ACTED,
        extra_fields={"owner_actions": 1, "decided_at": _now()},
    )
    if not done:
        await _append_edit(query, _already_text(order))
        return
    await _append_edit(
        query,
        "❌ <b>REJECTED</b>\nThe customer was notified.\n"
        f"<i>Rejected by mistake? Use</i> <code>/approval {order['order_code']}</code>",
    )


def _already_text(order: dict) -> str:
    status = order["status"]
    if status in ("APPROVED", "DELIVERED"):
        return f"ℹ️ Order <code>{order['order_code']}</code> is already <b>{status}</b> — final, no more actions."
    return (f"ℹ️ Order <code>{order['order_code']}</code> is <b>{status}</b> — this button was already used. "
            f"Use <code>/status {order['order_code']}</code>.")


# ═════════════════════════════════════════════════════════════════════════════
# /status  and  /approval  (second + LAST decision, with confirmation)
# ═════════════════════════════════════════════════════════════════════════════

def _status_card(order: dict) -> str:
    status = order["status"].upper()
    uname = order.get("username")
    handle = f"@{texts.esc(uname)}" if uname and uname != "N/A" else "no username"
    lines = [
        "🔎 <b>Order Status</b>",
        "",
        f"🆔 Order ID: <code>{texts.esc(order['order_code'])}</code>  (#{order['id']})",
        f"📋 Status: {texts.status_icon(status)} <b>{status}</b> — {texts.STATUS_LABEL.get(status, status)}",
        f"🤖 {texts.auto_verify_line(order)}",
        f"📦 Product: {texts.esc(order.get('product_name'))}",
        f"💰 Amount: {texts.money(order['total_price'])}",
        f"🔢 UTR: <code>{texts.esc(order.get('utr') or '-')}</code>",
        f"👤 Customer: {texts.esc(order.get('first_name'))} ({handle}) • <code>{order['user_id']}</code>",
        f"🕐 Created: {texts.fmt_time(order.get('created_at'))}",
    ]
    if order.get("dup_utr_of"):
        lines.append(f"⚠️ UTR already used on order <code>{texts.esc(order['dup_utr_of'])}</code>")
    if status == "DELIVERED":
        lines.append(f"🔑 Key: <code>{texts.esc(order.get('delivered_key'))}</code>")

    lines.append("")
    if status in ("PENDING", "REJECTED") and not order.get("final_locked"):
        lines.append(f"➡️ Decide / change: <code>/approval {order['order_code']}</code>")
    elif status in ("APPROVED", "DELIVERED") or order.get("final_locked"):
        lines.append("🔒 Final — no further action possible on this order.")
    elif status in ("DRAFT", "AWAIT_UTR", "AWAIT_SS"):
        lines.append("⌛ Customer has not finished sending payment proof yet.")
    return "\n".join(lines)


async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_admin(update):
        await _deny(update)
        return
    if not context.args:
        await update.message.reply_text("ℹ️ <b>Usage:</b> <code>/status ORDER_ID</code>", parse_mode="HTML")
        return
    order = await models.get_order_by_ref(context.args[0])
    if not order:
        await update.message.reply_text(f"⚠️ Order <code>{texts.esc(context.args[0])}</code> not found.",
                                        parse_mode="HTML")
        return
    await update.message.reply_text(_status_card(order), parse_mode="HTML")


async def approval_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/approval ORDER_ID — ask for confirmation, then the decision is FINAL."""
    if not _is_admin(update):
        await _deny(update)
        return
    if not context.args:
        await update.message.reply_text("ℹ️ <b>Usage:</b> <code>/approval ORDER_ID</code>", parse_mode="HTML")
        return

    order = await models.get_order_by_ref(context.args[0])
    if not order:
        await update.message.reply_text(f"⚠️ Order <code>{texts.esc(context.args[0])}</code> not found.",
                                        parse_mode="HTML")
        return

    status, code = order["status"].upper(), order["order_code"]
    if status in ("APPROVED", "DELIVERED"):
        await update.message.reply_text(
            f"🔒 Order <code>{code}</code> is already <b>{status}</b>.\n"
            "An approved order is final — it can't be actioned again.", parse_mode="HTML")
        return
    if status in ("DRAFT", "AWAIT_UTR", "AWAIT_SS", "CANCELLED"):
        await update.message.reply_text(
            f"ℹ️ Order <code>{code}</code> is <b>{status}</b> — the customer has not submitted it for "
            "approval, so there is nothing to approve.", parse_mode="HTML")
        return
    if order.get("final_locked"):
        await update.message.reply_text(
            f"🔒 Order <code>{code}</code> already had its final action (<b>{status}</b>). No more changes.",
            parse_mode="HTML")
        return

    text = (
        "⚠️ <b>Are you sure?</b>\n"
        "\n"
        f"Order <code>{code}</code> is currently <b>{status}</b>.\n"
        f"📦 {texts.esc(order.get('product_name'))} • 💰 {texts.money(order['total_price'])}\n"
        f"🤖 {texts.auto_verify_line(order)}\n"
        "\n"
        f"Are you sure about this <b>{status}</b> order? Tap a button below.\n"
        "<b>This is the second and last action on this order — it can't be changed again.</b>"
    )
    markup = InlineKeyboardMarkup([[
        btn("Approval ✅", f"apc_{code}", "success"),
        btn("Reject ❌", f"rjc_{code}", "danger"),
    ]])
    await update.message.reply_text(text, parse_mode="HTML", reply_markup=markup)


async def approval_confirm_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`apc_{code}` — final Approval ✅."""
    query = update.callback_query
    if not _is_admin(update):
        await _deny(update)
        return
    await query.answer()

    code = query.data.split("_", 1)[1]
    before = await models.get_order_by_code(code)
    if not before:
        await _append_edit(query, "⚠️ Order not found.")
        return

    res = await delivery.approve_and_deliver(
        context.bot, code, source="owner", from_statuses=["PENDING", "REJECTED"],
        extra_filter=_NOT_LOCKED, extra_fields={"owner_actions": 2, "decided_at": _now()},
        reapproved=(before["status"] == "REJECTED"),
    )
    if not res:
        await _append_edit(query, _already_text(before))
        return
    tail = "🔑 Key delivered to the customer." if res["key"] else \
        "⚠️ No keys in stock — add keys with /addkeys (waiting orders are delivered automatically)."
    await _append_edit(query, f"✅ <b>FINAL: APPROVED</b>\n{tail}\n🔒 No further action possible.")


async def reject_confirm_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`rjc_{code}` — final Reject ❌."""
    query = update.callback_query
    if not _is_admin(update):
        await _deny(update)
        return
    await query.answer()

    code = query.data.split("_", 1)[1]
    before = await models.get_order_by_code(code)
    if not before:
        await _append_edit(query, "⚠️ Order not found.")
        return

    final = {"owner_actions": 2, "final_locked": True, "decided_at": _now()}
    if before["status"] == "PENDING":
        done = await delivery.reject_order(
            context.bot, code, from_statuses=["PENDING"], extra_filter=_NOT_LOCKED, extra_fields=final)
    elif before["status"] == "REJECTED":
        # already rejected -> just make the rejection final (customer was already told)
        done = await models.transition_order(code, ["REJECTED"], final, extra_filter=_NOT_LOCKED)
    else:
        done = None

    if not done:
        await _append_edit(query, _already_text(before))
        return
    await _append_edit(query, "❌ <b>FINAL: REJECTED</b>\n🔒 No further action possible.")


# ═════════════════════════════════════════════════════════════════════════════
# /orders  /stats  /sendkey
# ═════════════════════════════════════════════════════════════════════════════

async def pending_orders_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_admin(update):
        await _deny(update)
        return
    orders = await models.get_pending_orders()
    if not orders:
        await update.message.reply_text("✅ No orders waiting for approval. All caught up! 🎉")
        return

    await update.message.reply_text(f"⏳ <b>Pending Orders ({len(orders)})</b>", parse_mode="HTML")
    for order in orders:
        uname = order.get("username")
        handle = f"@{texts.esc(uname)}" if uname and uname != "N/A" else "no username"
        text = (
            f"🆔 <code>{order['order_code']}</code> (#{order['id']})\n"
            f"👤 {texts.esc(order.get('first_name'))} ({handle})\n"
            f"📦 {texts.esc(order.get('product_name'))} • 💰 {texts.money(order['total_price'])}\n"
            f"🔢 UTR: <code>{texts.esc(order.get('utr') or '-')}</code>\n"
            f"🤖 {texts.auto_verify_line(order)}"
        )
        markup = InlineKeyboardMarkup([[
            btn("Approval ✅", f"approve_{order['order_code']}", "success"),
            btn("Reject ❌", f"reject_{order['order_code']}", "danger"),
        ]])
        await update.message.reply_text(text, parse_mode="HTML", reply_markup=markup)


async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_admin(update):
        await _deny(update)
        return
    s = await models.get_order_stats()
    upi = await models.get_upi_id()
    qr = await models.get_qr()
    await update.message.reply_text(
        "📊 <b>Store Dashboard</b>\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"📦 Total Orders: <b>{s['total_orders']}</b>\n"
        f"⏳ Pending (manual): <b>{s['pending_count']}</b>\n"
        f"✅ Approved (no key yet): <b>{s['approved_count']}</b>\n"
        f"📬 Delivered: <b>{s['delivered_count']}</b>\n"
        f"❌ Rejected: <b>{s['rejected_count']}</b>\n"
        f"🤖 Auto-verified: <b>{s['auto_count']}</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"💰 Revenue: <b>{texts.money(s['total_revenue'])}</b>\n"
        "\n"
        f"🏦 UPI ID: <code>{texts.esc(upi)}</code>\n"
        f"🖼 QR image: {'custom (/Nqr)' if qr else 'auto-generated'}\n"
        f"🤖 Auto-verify: {'ON ✅' if verifier.is_enabled() else 'OFF (manual approval only)'}",
        parse_mode="HTML",
    )


async def sendkey_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/sendkey ORDER_ID KEY — manually deliver a key (APPROVED / PENDING orders)."""
    if not _is_admin(update):
        await _deny(update)
        return
    if not context.args or len(context.args) < 2:
        await update.message.reply_text(
            "ℹ️ <b>Usage:</b> <code>/sendkey ORDER_ID KEY</code>", parse_mode="HTML")
        return

    ref = context.args[0]
    key_value = " ".join(context.args[1:])
    order = await models.get_order_by_ref(ref)
    if not order:
        await update.message.reply_text(f"⚠️ Order <code>{texts.esc(ref)}</code> not found.", parse_mode="HTML")
        return

    done = await models.transition_order(
        order["order_code"], ["APPROVED", "PENDING"],
        {"status": "DELIVERED", "delivered_key": key_value, "delivered_at": _now(),
         "final_locked": True, "approval_source": order.get("approval_source") or "owner"},
    )
    if not done:
        await update.message.reply_text(
            f"⚠️ Order <code>{order['order_code']}</code> is <b>{order['status']}</b>. "
            "Keys can only be sent for PENDING or APPROVED orders.", parse_mode="HTML")
        return
    done = (await models._with_product_names([done]))[0]
    await delivery.safe_send(
        context.bot, done["user_id"],
        texts.delivered_user(done, key_value, done.get("approval_source") or "owner"),
    )
    await update.message.reply_text(
        f"✅ Key delivered for order <code>{done['order_code']}</code>.", parse_mode="HTML")


# ═════════════════════════════════════════════════════════════════════════════
# Products
# ═════════════════════════════════════════════════════════════════════════════

async def addproduct_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/Addproduct Name | Price [| Description]  — the bot generates the product ID."""
    if not _is_admin(update):
        await _deny(update)
        return

    raw = _raw_args(update)
    parts = [p.strip() for p in raw.split("|")] if raw else []
    name = parts[0] if parts else ""
    if not name:
        await update.message.reply_text(
            "ℹ️ <b>Usage:</b>\n"
            "<code>/Addproduct Product Name | Price</code>\n"
            "\n<b>Example:</b>\n"
            "<code>/Addproduct King Mod — 3 Day | 450</code>\n"
            "\nThe Product ID is generated automatically and the product is added at the <b>top</b> of the list.",
            parse_mode="HTML")
        return
    if len(name) > 80:
        await update.message.reply_text("⚠️ Product name is too long (max 80 characters).")
        return

    description = parts[2] if len(parts) > 2 else ""
    if len(parts) > 1 and parts[1]:
        price = _parse_price(parts[1])
        if price is None:
            await update.message.reply_text("⚠️ Invalid price. Example: <code>/Addproduct Name | 99</code>",
                                            parse_mode="HTML")
            return
        await _create_product(update, name, price, description)
        return

    # no price given -> ask for it
    context.user_data.pop("adding_keys_product", None)
    context.user_data["adding_product"] = {"name": name, "description": description}
    await update.message.reply_text(
        f"💰 What is the <b>price</b> of <b>{texts.esc(name)}</b>?\nSend a number, e.g. <code>99</code> "
        "(or /cancel).", parse_mode="HTML")


async def _create_product(update: Update, name: str, price: float, description: str) -> None:
    product = await models.add_product(name, price, description)
    await update.message.reply_text(
        "✅ <b>Product added!</b>\n"
        "\n"
        f"🆔 Product ID: <code>{product['code']}</code>\n"
        f"📦 Name: <b>{texts.esc(name)}</b>\n"
        f"💰 Price: <b>{texts.money(price)}</b>\n"
        "📌 Position: top of the product list\n"
        "\n"
        f"Next: add keys with <code>/addkeys {product['code']}</code>\n"
        "<i>(The product shows 🔴 until it has at least one key.)</i>",
        parse_mode="HTML")


async def removeproduct_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/RemoveProduct PRODUCT_ID — asks Yes / No."""
    if not _is_admin(update):
        await _deny(update)
        return
    if not context.args:
        await update.message.reply_text(
            "ℹ️ <b>Usage:</b> <code>/RemoveProduct PRODUCT_ID</code>", parse_mode="HTML")
        return
    product = await models.get_product_by_ref(context.args[0])
    if not product or not product.get("is_active", True):
        await update.message.reply_text(
            f"⚠️ Product <code>{texts.esc(context.args[0])}</code> not found.", parse_mode="HTML")
        return

    ref = product.get("code") or product["id"]
    open_orders = await models.count_open_orders_for_product(product["id"])
    stock = await models.get_stock_count(product["id"])
    text = (
        "🗑 <b>Remove this product?</b>\n"
        "\n"
        f"🆔 ID: <code>{ref}</code>\n"
        f"📦 {texts.esc(product['name'])}\n"
        f"💰 {texts.money(product['price'])} • 🔑 {stock} key(s) in stock\n"
        + (f"⚠️ {open_orders} order(s) for this product are still in progress.\n" if open_orders else "")
        + "\nIt will disappear from the store immediately."
    )
    markup = InlineKeyboardMarkup([[
        btn("Yes ✅", f"rmy_{ref}", "success"), btn("No ❌", f"rmn_{ref}", "danger"),
    ]])
    await update.message.reply_text(text, parse_mode="HTML", reply_markup=markup)


async def remove_yes_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not _is_admin(update):
        await _deny(update)
        return
    await query.answer()
    product = await models.get_product_by_ref(query.data.split("_", 1)[1])
    if not product or not product.get("is_active", True):
        await _append_edit(query, "⚠️ Product not found (maybe already removed).")
        return
    await models.remove_product(product["id"])
    await _append_edit(query, "✅ <b>Product removed.</b>")


async def remove_no_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not _is_admin(update):
        await _deny(update)
        return
    await query.answer("Cancelled")
    await _append_edit(query, "↩️ <b>Cancelled</b> — the product was not removed.")


async def setprice_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_admin(update):
        await _deny(update)
        return
    if not context.args or len(context.args) < 2:
        await update.message.reply_text(
            "ℹ️ <b>Usage:</b> <code>/Setprice PRODUCT_ID 99</code>", parse_mode="HTML")
        return
    product = await models.get_product_by_ref(context.args[0])
    price = _parse_price(context.args[1])
    if not product:
        await update.message.reply_text("⚠️ Product not found.")
        return
    if price is None:
        await update.message.reply_text("⚠️ Invalid price.")
        return
    await models.update_product(product["id"], {"price": price})
    await update.message.reply_text(
        f"✅ <b>{texts.esc(product['name'])}</b> price is now <b>{texts.money(price)}</b>.", parse_mode="HTML")


async def rename_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_admin(update):
        await _deny(update)
        return
    parts = (update.message.text or "").split(None, 2)
    if len(parts) < 3:
        await update.message.reply_text(
            "ℹ️ <b>Usage:</b> <code>/Rename PRODUCT_ID New Name</code>", parse_mode="HTML")
        return
    product = await models.get_product_by_ref(parts[1])
    new_name = parts[2].strip()
    if not product:
        await update.message.reply_text("⚠️ Product not found.")
        return
    if not new_name or len(new_name) > 80:
        await update.message.reply_text("⚠️ Name must be 1–80 characters.")
        return
    await models.update_product(product["id"], {"name": new_name})
    await update.message.reply_text(f"✅ Renamed to <b>{texts.esc(new_name)}</b>.", parse_mode="HTML")


async def addcategory_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/addcategory <emoji> <name> | <description>  (kept for compatibility)."""
    if not _is_admin(update):
        await _deny(update)
        return
    if not context.args or len(context.args) < 2:
        await update.message.reply_text(
            "ℹ️ <b>Usage:</b> <code>/addcategory 🎬 Name | description</code>", parse_mode="HTML")
        return
    emoji = context.args[0]
    rest = " ".join(context.args[1:])
    name, _, description = rest.partition("|")
    name, description = name.strip(), description.strip()
    if not name:
        await update.message.reply_text("⚠️ Category name cannot be empty.")
        return
    cid = await models.add_category(name, description, emoji)
    await update.message.reply_text(f"✅ Category created (#{cid}): {emoji} {texts.esc(name)}", parse_mode="HTML")


# ── /addkeys (two-step) ──────────────────────────────────────────────────────

async def addkeys_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_admin(update):
        await _deny(update)
        return
    if not context.args:
        await update.message.reply_text(
            "ℹ️ <b>Usage:</b> <code>/addkeys PRODUCT_ID</code>\nThen send the keys, one per line.",
            parse_mode="HTML")
        return
    product = await models.get_product_by_ref(context.args[0])
    if not product:
        await update.message.reply_text(
            f"⚠️ Product <code>{texts.esc(context.args[0])}</code> not found.", parse_mode="HTML")
        return

    context.user_data.pop("adding_product", None)
    context.user_data["adding_keys_product"] = product["id"]
    await update.message.reply_text(
        f"📝 <b>Add keys for:</b> {texts.esc(product['name'])}\n"
        "\nSend the keys now, <b>one per line</b>. (/cancel to stop)", parse_mode="HTML")


async def admin_text_state(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """
    Handles the owner's follow-up messages (keys after /addkeys, price after /Addproduct).
    Returns True if the message was consumed.
    """
    ud = context.user_data
    text = update.message.text or ""

    product_id = ud.get("adding_keys_product")
    if product_id:
        keys = [line.strip() for line in text.splitlines() if line.strip()]
        if not keys:
            await update.message.reply_text("⚠️ No valid keys found. Send keys one per line.")
            return True
        count = await models.add_digital_keys(product_id, keys)
        ud.pop("adding_keys_product", None)
        product = await models.get_product(product_id)
        delivered = await delivery.deliver_waiting_orders(context.bot, product_id)
        msg = (
            f"✅ <b>{count}</b> key(s) added to <b>{texts.esc(product['name'] if product else product_id)}</b>.\n"
            f"📊 New stock: <b>{await models.get_stock_count(product_id)}</b>"
        )
        if delivered:
            msg += f"\n📬 Delivered to <b>{delivered}</b> waiting order(s)."
        await update.message.reply_text(msg, parse_mode="HTML")
        return True

    pending = ud.get("adding_product")
    if pending:
        price = _parse_price(text)
        if price is None:
            await update.message.reply_text("⚠️ Please send a valid price number, e.g. <code>99</code> (or /cancel).",
                                            parse_mode="HTML")
            return True
        ud.pop("adding_product", None)
        await _create_product(update, pending["name"], price, pending.get("description", ""))
        return True

    return False


async def cancel_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_admin(update):
        return
    had = context.user_data.pop("adding_keys_product", None) or context.user_data.pop("adding_product", None)
    context.user_data.pop("adding_product", None)
    await update.message.reply_text("↩️ Cancelled." if had else "Nothing to cancel.")


# ═════════════════════════════════════════════════════════════════════════════
# Payment settings — change UPI ID / QR without restarting the bot
# ═════════════════════════════════════════════════════════════════════════════

async def nupi_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/Nupi new@upi"""
    if not _is_admin(update):
        await _deny(update)
        return
    if not context.args:
        await update.message.reply_text(
            f"ℹ️ <b>Usage:</b> <code>/Nupi new@upi</code>\nCurrent UPI ID: <code>{texts.esc(await models.get_upi_id())}</code>",
            parse_mode="HTML")
        return
    upi = context.args[0].strip()
    if not _UPI_RE.match(upi):
        await update.message.reply_text("⚠️ That is not a valid UPI ID. Example: <code>name@bank</code>",
                                        parse_mode="HTML")
        return
    await models.set_setting("upi_id", upi)
    await update.message.reply_text(
        f"✅ <b>UPI ID updated:</b> <code>{texts.esc(upi)}</code>\n"
        "It is live everywhere right now (payment pages + auto-generated QR).\n"
        "<i>If you use a custom QR image, update it too with</i> <code>/Nqr</code>.",
        parse_mode="HTML")


async def nqr_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/Nqr <image/page url>   |   reply to a photo with /Nqr   |   /Nqr reset"""
    if not _is_admin(update):
        await _deny(update)
        return

    msg = update.message
    arg = context.args[0].strip() if context.args else ""

    if arg.lower() in ("reset", "off", "default"):
        await models.delete_qr()
        await msg.reply_text("✅ Custom QR removed. The bot now generates a UPI QR automatically from the UPI ID.")
        return

    data, mime, source = None, None, arg
    replied = msg.reply_to_message
    if not arg and replied and (replied.photo or (replied.document and (replied.document.mime_type or "").startswith("image/"))):
        file_id = replied.photo[-1].file_id if replied.photo else replied.document.file_id
        try:
            tg_file = await context.bot.get_file(file_id)
            data = bytes(await tg_file.download_as_bytearray())
        except TelegramError:
            await msg.reply_text("⚠️ Could not download that photo. Try again or send an image link.")
            return
        mime, source = qrtools.sniff_image(data) or "image/jpeg", "telegram-photo"
    elif arg:
        wait = await msg.reply_text("⏳ Downloading the QR image…")
        data, mime, error = await qrtools.fetch_image_from_url(arg)
        try:
            await wait.delete()
        except TelegramError:
            pass
        if not data:
            await msg.reply_text(f"⚠️ {texts.esc(error)}", parse_mode="HTML")
            return
    else:
        await msg.reply_text(
            "ℹ️ <b>Usage:</b>\n"
            "<code>/Nqr https://site.com/qr.png</code> (image link or a web page with the QR)\n"
            "or reply to a photo with <code>/Nqr</code>\n"
            "<code>/Nqr reset</code> — back to the auto-generated QR",
            parse_mode="HTML")
        return

    # Make sure Telegram accepts the image BEFORE saving it
    try:
        await msg.reply_photo(
            photo=io.BytesIO(data),
            caption="✅ <b>QR image updated.</b>\nThis is how it will appear on every payment page.",
            parse_mode="HTML")
    except TelegramError as exc:
        await msg.reply_text(f"⚠️ Telegram rejected this image ({texts.esc(exc)}). Try a different image.",
                             parse_mode="HTML")
        return
    await models.save_qr(data, mime or "image/png", source)
