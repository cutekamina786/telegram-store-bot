"""Start command, main menu (all products directly), /help and support."""

import logging

from telegram import Update, InlineKeyboardMarkup, ReplyKeyboardMarkup
from telegram.error import TelegramError
from telegram.ext import ContextTypes

import emoji_config
import media
import models
import store_config
import texts
import userstore
from config import CURRENCY_SYMBOL
from handlers.ui import btn, url_btn

logger = logging.getLogger(__name__)

MAX_PRODUCT_BUTTONS = 90   # Telegram allows 100 buttons per message


def product_emoji(product: dict, in_stock: bool) -> str:
    """A different emoji for every product (pool / overrides in emoji_config.py); 🔴 when out of stock."""
    if not in_stock:
        return emoji_config.placeholder_of(emoji_config.OUT_OF_STOCK_EMOJI, "🔴")
    overrides = emoji_config.PRODUCT_EMOJI_OVERRIDES or {}
    for key in (product.get("code"), product.get("id"), product.get("name")):
        if key is not None and key in overrides:
            return emoji_config.placeholder_of(overrides[key], "🟢")
    pool = emoji_config.PRODUCT_EMOJI_POOL
    if not pool:
        return "🟢"
    return emoji_config.placeholder_of(pool[int(product["id"]) % len(pool)], "🟢")


async def build_main_keyboard() -> InlineKeyboardMarkup:
    """
    ALL products (blue, tap = Single Buy) + 🛒 Buy Multiple Together (green)
    + My Orders / Support (blue) + Payment Proof / How to Buy (blue) + Admin (red).
    """
    products = await models.get_active_products()
    stock = await models.get_stock_counts()

    rows = []
    for p in products[:MAX_PRODUCT_BUTTONS]:
        in_stock = stock.get(p["id"], 0) > 0
        label = f"{product_emoji(p, in_stock)} {p['name']} — {CURRENCY_SYMBOL}{texts.fmt_price(p['price'])}"
        rows.append([btn(label, f"prod_{p['id']}" if in_stock else "noop", "primary")])

    rows.append([btn("🛒 Buy Multiple Together", "multi", "success")])
    rows.append([btn("📦 My Orders", "myorders", "primary"), btn("💬 Support", "support", "primary")])
    rows.append([url_btn("📸 Payment Proof", store_config.PAYMENT_PROOF_URL, "primary"),
                 btn("❓ How to Buy", "howtobuy", "primary")])
    rows.append([url_btn("👑 Admin", store_config.ADMIN_CONTACT_URL, "danger")])
    return InlineKeyboardMarkup(rows)


# ── Buy Multiple Together: choose Double / Triple / 5 Order / All Select ────

def plan_menu_text(add_more: bool) -> str:
    if add_more:
        return ("➕ <b>Add more products</b>\n\n"
                "The product you were buying will stay selected — you can change it on the next screen.\n"
                "Choose your order type 👇")
    return ("🛒 <b>Buy Multiple Together</b>\n\n"
            "Buy more products together and get a <b>special price</b> 🎁\n"
            "Choose your order type 👇")


async def build_plan_keyboard(with_single: bool) -> InlineKeyboardMarkup:
    plans = await models.get_plans()
    available = len(await models.get_available_products())

    rows = []
    for plan in plans:
        if plan["key"] == "single" and not with_single:
            continue
        if plan["key"] == "single":
            label = f"{plan['emoji']} {plan['label']} — Any 1 product"
        elif plan["max"] is None:
            label = f"{plan['emoji']} {plan['label']} — All {available} for {CURRENCY_SYMBOL}{texts.fmt_price(plan['price'])}"
        else:
            label = f"{plan['emoji']} {plan['label']} — Any {plan['max']} for {CURRENCY_SYMBOL}{texts.fmt_price(plan['price'])}"
        rows.append([btn(label, f"plan_{plan['key']}")])
    rows.append([btn("🔙 Back", "menu_main")])
    return InlineKeyboardMarkup(rows)


async def show_plan_menu(query, with_single: bool, add_more: bool) -> None:
    """Edit the current (text) message into the plan menu."""
    await query.edit_message_text(
        plan_menu_text(add_more), parse_mode="HTML",
        reply_markup=await build_plan_keyboard(with_single),
    )


async def send_plan_menu(bot, chat_id: int, with_single: bool, add_more: bool) -> None:
    await bot.send_message(
        chat_id, plan_menu_text(add_more), parse_mode="HTML",
        reply_markup=await build_plan_keyboard(with_single),
    )


async def multi_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`multi` — 🛒 Buy Multiple Together."""
    query = update.callback_query
    await query.answer()
    await models.reset_selection(update.effective_user.id, carry=[], with_single=False)
    await show_plan_menu(query, with_single=False, add_more=False)


async def _menu_text() -> str:
    text = texts.welcome_text()
    if not await models.get_active_products():
        text += texts.NO_PRODUCTS_TEXT
    return text


async def send_welcome(bot, chat_id: int) -> None:
    """Send the welcome text + all products. Used by /start, Cancel and Back."""
    await bot.send_message(
        chat_id=chat_id,
        text=await _menu_text(),
        parse_mode="HTML",
        reply_markup=await build_main_keyboard(),
        disable_web_page_preview=True,
    )


def build_reply_keyboard() -> ReplyKeyboardMarkup:
    """The 4 buttons at the bottom of the chat (they type the command for the user)."""
    return ReplyKeyboardMarkup(
        [[texts.BTN_PRODUCTS, texts.BTN_ORDERS], [texts.BTN_HELP, texts.BTN_SUPPORT]],
        resize_keyboard=True, is_persistent=True,
    )


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    # Images / videos first (store_config.START_MEDIA), then the menu text
    await media.send_media(context.bot, update.effective_chat.id, store_config.START_MEDIA, tag="start")
    if user:
        await userstore.track(user)
        # The bottom menu keyboard is sent once per user (Telegram keeps it afterwards)
        if await userstore.claim_keyboard(user.id):
            await context.bot.send_message(
                update.effective_chat.id, texts.MENU_READY_TEXT, parse_mode="HTML",
                reply_markup=build_reply_keyboard(),
            )
    await send_welcome(context.bot, update.effective_chat.id)


async def menu_button_router(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Taps on the bottom keyboard run the matching command."""
    from handlers import orders   # local import (avoids a circular import)
    label = (update.message.text or "").strip()
    if label == texts.BTN_PRODUCTS:
        await start_command(update, context)
    elif label == texts.BTN_ORDERS:
        await orders.my_orders_command(update, context)
    elif label == texts.BTN_HELP:
        await help_command(update, context)
    elif label == texts.BTN_SUPPORT:
        await support_command(update, context)


async def support_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(texts.support_text(), parse_mode="HTML")


async def main_menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`menu_main` (and the old Browse / platform buttons) -> show the product list."""
    query = update.callback_query
    await query.answer()
    try:
        await query.edit_message_text(
            await _menu_text(), parse_mode="HTML",
            reply_markup=await build_main_keyboard(), disable_web_page_preview=True,
        )
    except TelegramError:
        # The message was a photo (payment page) or is unchanged -> send a fresh menu
        try:
            await query.message.delete()
        except TelegramError:
            pass
        await send_welcome(context.bot, query.message.chat_id)


async def support_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    await query.edit_message_text(
        texts.support_text(), parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([[btn("🔙 Back to Menu", "menu_main")]]),
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        texts.help_text(), parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([[btn("🛒 Browse Products", "menu_main")]]),
    )


async def howtobuy_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`howtobuy` — the ❓ How to Buy button runs the existing /help command."""
    await update.callback_query.answer()
    await help_command(update, context)


async def noop_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.callback_query.answer("⚠️ This product is out of stock right now.", show_alert=True)


async def expired_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Catch-all for buttons from very old messages."""
    query = update.callback_query
    await query.answer("This button has expired. Please send /start again.", show_alert=True)
