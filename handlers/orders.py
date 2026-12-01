"""Order listing and detail handlers for customers."""

from telegram import Update, InlineKeyboardMarkup
from telegram.ext import ContextTypes

import models
import texts
from handlers.ui import btn


async def _show_orders(update: Update, context: ContextTypes.DEFAULT_TYPE, *, edit: bool) -> None:
    user_id = update.effective_user.id
    orders = await models.get_user_orders(user_id)

    if not orders:
        text = (
            "📦 <b>My Orders</b>\n\n"
            "You haven't placed any orders yet.\n"
            "Pick a product from the menu to get started! 🛒"
        )
        keyboard = [[btn("🛒 Browse Products", "menu_main")]]
    else:
        keyboard = []
        for order in orders[:40]:
            label = (
                f"{order['order_code']} | {order.get('product_name', 'Unknown')} | "
                f"{texts.status_icon(order['status'])} {order['status']} | "
                f"{texts.money(order['total_price'])}"
            )
            keyboard.append([btn(label, f"order_{order['order_code']}")])
        text = "📦 <b>My Orders</b>\n\nTap an order to view details 👇"
        keyboard.append([btn("🔙 Back to Menu", "menu_main")])

    markup = InlineKeyboardMarkup(keyboard)
    if edit:
        await update.callback_query.edit_message_text(text, parse_mode="HTML", reply_markup=markup)
    else:
        await update.message.reply_text(text, parse_mode="HTML", reply_markup=markup)


async def my_orders_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.callback_query.answer()
    await _show_orders(update, context, edit=True)


async def my_orders_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _show_orders(update, context, edit=False)


async def order_detail_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`order_{code}` (or an old numeric `order_{id}`) — full order details."""
    query = update.callback_query
    await query.answer()

    ref = query.data.split("_", 1)[1]
    order = await models.get_order_by_ref(ref)
    back = InlineKeyboardMarkup([[btn("🔙 Back to Orders", "myorders")]])

    if not order:
        await query.edit_message_text("⚠️ Order not found.", reply_markup=back)
        return
    if order["user_id"] != update.effective_user.id:
        await query.edit_message_text("⛔ This order doesn't belong to you.", reply_markup=back)
        return

    status = order["status"].upper()
    text = (
        f"🧾 <b>Order {texts.esc(order['order_code'])}</b>\n"
        "\n"
        f"📦 Product: <b>{texts.esc(order.get('product_name'))}</b>\n"
        f"💰 Amount: <b>{texts.money(order['total_price'])}</b>\n"
        f"📋 Status: {texts.status_icon(status)} <b>{texts.STATUS_LABEL.get(status, status)}</b>\n"
        f"🕐 Placed: {texts.fmt_time(order.get('created_at'))}\n"
    )

    if status == "DELIVERED" and order.get("delivered_key"):
        text += (
            "\n━━━━━━━━━━━━━━━━━━\n"
            "🔑 <b>Here is Your reward:</b>\n"
            f"<code>{texts.esc(order['delivered_key'])}</code>\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "\n<i>Tap the link above to copy it.</i>"
        )
    elif status == "REJECTED":
        text += "\nℹ️ <i>Your payment was not verified. Contact support if you believe this is an mistake.</i>"
    elif status == "PENDING":
        text += "\n⏳ <i>The owner is checking your payment. Please wait...</i>"

    await query.edit_message_text(text, parse_mode="HTML", reply_markup=back)
