"""Product tap handler. The product list itself is the main menu (see start.py)."""

from telegram import Update
from telegram.ext import ContextTypes

import models
from handlers import cart


async def product_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`prod_{id}` — user tapped a product in the main list -> open its payment page."""
    query = update.callback_query
    product_id = int(query.data.split("_", 1)[1])
    product = await models.get_product(product_id)

    if not product or not product.get("is_active", True):
        await query.answer("⚠️ This product is no longer available.", show_alert=True)
        return

    if await models.get_stock_count(product_id) <= 0:
        await query.answer("⚠️ This product is out of stock right now. Please check back later!",
                           show_alert=True)
        return

    await query.answer()
    await cart.show_payment_page(update, context, product)
