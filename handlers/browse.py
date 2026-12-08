"""
Order-type menu + product selection screen.

Flow:  /start -> tap a product            = Single Buy  -> payment page
       /start -> 🛒 Buy Multiple Together -> pick Double / Triple / 5 Order / All Select
       payment page -> ➕ Add More Products -> same plan menu (with Single) and the product stays selected
       -> tap products to toggle  ✅ selected / ✖️ not selected
       -> [🔙 Back]  or  [Next ➡️] -> payment page (I Have Paid / Add More / Cancel)
"""

import logging

from telegram import Update, InlineKeyboardMarkup
from telegram.error import TelegramError
from telegram.ext import ContextTypes

import media
import models
import plans as plans_mod
import texts
from config import CURRENCY_SYMBOL
from handlers import cart, coupon as coupon_h, start
from handlers.ui import btn

logger = logging.getLogger(__name__)

MAX_PRODUCT_BUTTONS = 90   # Telegram allows 100 buttons per message (we need a few for navigation)
EXPIRED_TEXT = "⚠️ This selection has expired. Please send /start and choose again."


# ── Screen ───────────────────────────────────────────────────────────────────

async def _build_screen(plan: dict, selected_ids: list):
    """Returns (text, markup, selected_products, available_products)."""
    products = await models.get_active_products()
    stock = await models.get_stock_counts()
    available = [p for p in products if stock.get(p["id"], 0) > 0]
    chosen = set(selected_ids)
    selected = [p for p in available if p["id"] in chosen]

    limit = plans_mod.plan_limit(plan, len(available))
    price, special, total = plans_mod.price_for(plan, selected, len(available))
    special_price = plan.get("price")

    # ── text
    if plan["key"] == "single":
        rule = "Select <b>1 product</b>."
    elif plan["max"] is None:
        rule = (f"Select <b>all {len(available)} products</b> to get the special price "
                f"<b>{CURRENCY_SYMBOL}{texts.fmt_price(special_price)}</b> 🎁")
    else:
        rule = (f"Select up to <b>{plan['max']} products</b>. Pick all {plan['max']} to get the special price "
                f"<b>{CURRENCY_SYMBOL}{texts.fmt_price(special_price)}</b> 🎁")

    lines = [
        f"{plan['emoji']} <b>{texts.esc(plan['label'])}</b>",
        "",
        rule,
        "✅ = selected   ✖️ = not selected   <i>(tap a product to select / unselect)</i>",
        "",
        f"Selected: <b>{len(selected)}/{limit}</b>",
    ]
    if selected:
        price_line = f"💰 Price: <b>{CURRENCY_SYMBOL}{texts.fmt_price(price)}</b>"
        if special:
            price_line += f"  🎁 <i>special price applied (you save {CURRENCY_SYMBOL}{texts.fmt_price(total - price)})</i>"
        lines.append(price_line)
    else:
        lines.append("💰 Price: —")
    if special_price is not None and limit and 0 < len(selected) < limit:
        lines.append(f"💡 Select {limit - len(selected)} more for the special price "
                     f"{CURRENCY_SYMBOL}{texts.fmt_price(special_price)}")
    if not available:
        lines += ["", "🛒 No products are available right now. Please check back soon!"]
    out_of_stock = len(products) - len(available)
    if out_of_stock > 0 and available:
        lines.append(f"\n🔴 = out of stock ({out_of_stock})")
    text = "\n".join(lines)

    # ── buttons
    single = plan["key"] == "single"
    shown = products[:MAX_PRODUCT_BUTTONS]
    labels = []
    for p in shown:
        if stock.get(p["id"], 0) <= 0:
            labels.append((f"🔴 {p['name']}", "noop"))
            continue
        mark = "✅" if p["id"] in chosen else "✖️"
        label = f"{mark} {p['name']}"
        if single:
            label += f" — {CURRENCY_SYMBOL}{texts.fmt_price(p['price'])}"
        labels.append((label, f"sel_{p['id']}"))

    two_columns = (not single) and labels and max(len(l) for l, _ in labels) <= 22
    rows = []
    if two_columns:
        for i in range(0, len(labels), 2):
            rows.append([btn(l, d, "primary") for l, d in labels[i:i + 2]])
    else:
        rows = [[btn(l, d, "primary")] for l, d in labels]

    if plan["max"] is None:
        rows.append([btn("✅ Select All", "selall"), btn("🧹 Clear", "selclr")])
    elif not single and selected:
        rows.append([btn("🧹 Clear", "selclr")])

    rows.append([btn("🔙 Back", "multiback"), btn("Next ➡️", "selnext", "success")])
    return text, InlineKeyboardMarkup(rows), selected, available


async def _render(query, plan: dict, selected_ids: list) -> None:
    text, markup, _, _ = await _build_screen(plan, selected_ids)
    try:
        await query.edit_message_text(text, parse_mode="HTML", reply_markup=markup)
    except TelegramError as exc:
        if "not modified" not in str(exc).lower():
            logger.warning("selection edit failed: %s", exc)


async def _load(update: Update):
    """(selection_doc, plan) of the tapping user, or (None, None) if expired."""
    sel = await models.get_selection(update.effective_user.id)
    if not sel:
        return None, None
    plan = plans_mod.get_plan(await models.get_plans(), sel.get("plan"))
    return (sel, plan) if plan else (None, None)


# ── Handlers ─────────────────────────────────────────────────────────────────

async def plan_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`plan_{key}` — user picked an order type."""
    query = update.callback_query
    key = query.data.split("_", 1)[1]
    plan = plans_mod.get_plan(await models.get_plans(), key)
    if not plan:
        await query.answer("This option is no longer available.", show_alert=True)
        return
    await query.answer()

    # Products carried over from "➕ Add More Products" start as selected
    sel = await models.get_selection(update.effective_user.id) or {}
    available = await models.get_available_products()
    available_ids = [p["id"] for p in available]
    carry = [i for i in sel.get("carry", []) if i in available_ids]
    carry = carry[:plans_mod.plan_limit(plan, len(available_ids))]

    await models.save_selection(update.effective_user.id, key, carry)
    await _render(query, plan, carry)


async def multiback_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`multiback` — Back from the selection screen to the plan menu."""
    query = update.callback_query
    await query.answer()
    uid = update.effective_user.id
    sel = await models.get_selection(uid) or {}
    carry = sel.get("carry", [])
    with_single = bool(sel.get("with_single"))
    await models.reset_selection(uid, carry=carry, with_single=with_single)
    await start.show_plan_menu(query, with_single=with_single, add_more=bool(carry))


async def product_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`prod_{id}` — tapped a product in the main list = Single Buy -> coupon screen -> payment page."""
    query = update.callback_query
    product = await models.get_product(int(query.data.split("_", 1)[1]))

    if not product or not product.get("is_active", True):
        await query.answer("⚠️ This product is no longer available.", show_alert=True)
        return
    if await models.get_stock_count(product["id"]) <= 0:
        await query.answer("⚠️ This product is out of stock right now. Please check back later!",
                           show_alert=True)
        return

    await query.answer()
    # Coupon step: "Are you sure?" screen with [Apply Coupon] [Next] [Back]
    context.user_data.pop("coupon_wait", None)

    # This product's images / videos (store_config.PRODUCT_MEDIA) are sent FIRST
    items = media.media_for_product(product)
    if items:
        chat_id = query.message.chat_id
        sent = await media.send_media(context.bot, chat_id, items, tag=f"prod_{product['id']}")
        if sent < 0:        # double tap: the first tap is already sending the media
            return
        if sent > 0:
            # the menu message is now ABOVE the media -> show the confirm screen BELOW it
            try:
                await query.message.delete()
            except TelegramError:
                pass
            text, markup = coupon_h._confirm_content(product)
            await context.bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=markup)
            return
    await coupon_h.show_confirm(query, product)


async def toggle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`sel_{product_id}` — tap a product to select / unselect it."""
    query = update.callback_query
    sel, plan = await _load(update)
    if not sel:
        await query.answer(EXPIRED_TEXT, show_alert=True)
        return

    product_id = int(query.data.split("_", 1)[1])
    products = await models.get_available_products()
    available_ids = [p["id"] for p in products]
    if product_id not in available_ids:
        await query.answer("⚠️ This product is out of stock right now.", show_alert=True)
        await _render(query, plan, [i for i in sel["selected"] if i in available_ids])
        return

    ids = [i for i in sel["selected"] if i in available_ids]
    limit = plans_mod.plan_limit(plan, len(available_ids))
    if product_id in ids:
        ids.remove(product_id)
    elif plan["max"] == 1:
        ids = [product_id]                      # Single Buy: choosing another product replaces the first
    elif len(ids) >= limit:
        await query.answer(f"You can select only {limit} product(s) in {plan['label']}. "
                           "Unselect one first.", show_alert=True)
        return
    else:
        ids.append(product_id)

    await query.answer()
    await models.save_selection(update.effective_user.id, plan["key"], ids)
    await _render(query, plan, ids)


async def select_all_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    sel, plan = await _load(update)
    if not sel:
        await query.answer(EXPIRED_TEXT, show_alert=True)
        return
    await query.answer()
    ids = [p["id"] for p in await models.get_available_products()]
    limit = plans_mod.plan_limit(plan, len(ids))
    ids = ids[:limit]
    await models.save_selection(update.effective_user.id, plan["key"], ids)
    await _render(query, plan, ids)


async def clear_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    sel, plan = await _load(update)
    if not sel:
        await query.answer(EXPIRED_TEXT, show_alert=True)
        return
    await query.answer("Selection cleared")
    await models.save_selection(update.effective_user.id, plan["key"], [])
    await _render(query, plan, [])


async def next_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`selnext` — go to the payment page with the selected products."""
    query = update.callback_query
    user_id = update.effective_user.id
    sel, plan = await _load(update)
    if not sel:
        await query.answer(EXPIRED_TEXT, show_alert=True)
        return

    _, _, selected, available = await _build_screen(plan, sel["selected"])
    if not selected:
        await query.answer("Please select at least 1 product first.", show_alert=True)
        return
    if len(selected) < len(sel["selected"]):
        await query.answer("Some selected products just went out of stock and were removed. "
                           "Please check your selection.", show_alert=True)
        await models.save_selection(user_id, plan["key"], [p["id"] for p in selected])
        await _render(query, plan, [p["id"] for p in selected])
        return

    # Atomic: only the FIRST tap on Next continues (double-tap safe)
    if await models.pop_selection(user_id) is None:
        await query.answer()
        return

    price, _, _ = plans_mod.price_for(plan, selected, len(available))
    await query.answer()
    await cart.show_payment_page(update, context, selected, plan, price)
