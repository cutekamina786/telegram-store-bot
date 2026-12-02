"""Start command, main menu (all products directly), /help and support."""

import logging

from telegram import Update, InlineKeyboardMarkup
from telegram.error import TelegramError
from telegram.ext import ContextTypes

import models
import texts
from config import CURRENCY_SYMBOL
from handlers.ui import btn

logger = logging.getLogger(__name__)

async def build_main_keyboard() -> InlineKeyboardMarkup:
    """The 5 order types (Single / Double / Triple / 5 Order / All Select) + My Orders / Support."""
    plans = await models.get_plans()
    available = len(await models.get_available_products())

    rows = []
    for plan in plans:
        if plan["key"] == "single":
            label = f"{plan['emoji']} {plan['label']} — Any 1 product"
        elif plan["max"] is None:
            label = f"{plan['emoji']} {plan['label']} — All {available} for {CURRENCY_SYMBOL}{texts.fmt_price(plan['price'])}"
        else:
            label = f"{plan['emoji']} {plan['label']} — Any {plan['max']} for {CURRENCY_SYMBOL}{texts.fmt_price(plan['price'])}"
        rows.append([btn(label, f"plan_{plan['key']}")])

    rows.append([btn("📦 My Orders", "myorders"), btn("💬 Support", "support")])
    return InlineKeyboardMarkup(rows)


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


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await send_welcome(context.bot, update.effective_chat.id)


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


async def noop_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.callback_query.answer("⚠️ This product is out of stock right now.", show_alert=True)


async def expired_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Catch-all for buttons from very old messages."""
    query = update.callback_query
    await query.answer("This button has expired. Please send /start again.", show_alert=True)
