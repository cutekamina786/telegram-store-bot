"""
Single entry point for plain text / media messages.

python-telegram-bot runs only ONE handler per message, so this router decides:
owner step-by-step input (add keys / add product price)  ->  else customer payment flow.
"""

from telegram import Update
from telegram.ext import ContextTypes

import models
from config import ADMIN_CHAT_ID
from handlers import admin, payment
from handlers import coupon as coupon_h


async def text_router(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or not update.message:
        return

    if user.id == ADMIN_CHAT_ID and await admin.admin_text_state(update, context):
        return

    if await coupon_h.handle_text(update, context):   # customer typed a coupon code
        return

    order = await models.get_user_active_order(user.id)
    if order:
        await payment.handle_text(update, context, order)


async def media_router(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or not update.message:
        return

    if user.id == ADMIN_CHAT_ID and await admin.admin_media_state(update, context):
        return

    order = await models.get_user_active_order(user.id)
    if order:
        await payment.handle_media(update, context, order)
