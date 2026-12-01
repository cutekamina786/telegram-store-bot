"""
All customer-facing text lives here (pure English) so it is easy to edit.

Fancy fonts:   mb("text") -> 𝐛𝐨𝐥𝐝      mono("text") -> 𝚖𝚘𝚗𝚘
Every text is sent with parse_mode="HTML", so anything dynamic goes through esc().
"""

import html
from datetime import datetime, timedelta, timezone

from config import CURRENCY_SYMBOL, SUPPORT_USERNAME

IST = timezone(timedelta(hours=5, minutes=30))


# ── Fancy-font helpers ───────────────────────────────────────────────────────

def _convert(s: str, upper: int, lower: int, digit: int) -> str:
    out = []
    for ch in s:
        if "A" <= ch <= "Z":
            out.append(chr(upper + ord(ch) - ord("A")))
        elif "a" <= ch <= "z":
            out.append(chr(lower + ord(ch) - ord("a")))
        elif "0" <= ch <= "9":
            out.append(chr(digit + ord(ch) - ord("0")))
        else:
            out.append(ch)
    return "".join(out)


def mb(s: str) -> str:
    """Mathematical bold:  Hello 12 -> 𝐇𝐞𝐥𝐥𝐨 𝟏𝟐"""
    return _convert(s, 0x1D400, 0x1D41A, 0x1D7CE)


def mono(s: str) -> str:
    """Monospace letters:  Hello 12 -> 𝙷𝚎𝚕𝚕𝚘 𝟷𝟸"""
    return _convert(s, 0x1D670, 0x1D68A, 0x1D7F6)


def esc(value) -> str:
    return html.escape(str(value if value is not None else ""), quote=False)


def fmt_price(price) -> str:
    """80.0 -> '80', 99.5 -> '99.50'"""
    try:
        p = float(price)
    except (TypeError, ValueError):
        return esc(price)
    return str(int(p)) if p == int(p) else f"{p:.2f}"


def money(price) -> str:
    return f"{CURRENCY_SYMBOL}{fmt_price(price)}"


def fmt_time(dt) -> str:
    """UTC datetime from MongoDB -> '01 Dec 2026, 09:39 PM IST'"""
    if not dt:
        return "-"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST).strftime("%d %b %Y, %I:%M %p IST")


# ── Status helpers ───────────────────────────────────────────────────────────

STATUS_EMOJI = {
    "DRAFT": "📝", "AWAIT_UTR": "🕓", "AWAIT_SS": "🕓", "PENDING": "⏳",
    "APPROVED": "✅", "DELIVERED": "📬", "REJECTED": "❌", "CANCELLED": "🚫",
}

STATUS_LABEL = {
    "DRAFT": "Payment not submitted", "AWAIT_UTR": "Waiting for UTR",
    "AWAIT_SS": "Waiting for screenshot", "PENDING": "Pending (owner review)",
    "APPROVED": "Approved (order will be sent)", "DELIVERED": "Order Approved & delivered",
    "REJECTED": "Order is Rejected", "CANCELLED": "Order is Cancelled",
}


def status_icon(status: str) -> str:
    return STATUS_EMOJI.get((status or "").upper(), "❓")


def auto_verify_line(order: dict) -> str:
    return "Auto Verify: Yes ✅" if order.get("auto_verified") else "Auto Verify: No ❌"


# ── /start ───────────────────────────────────────────────────────────────────

def welcome_text() -> str:
    return (
        "▪️" + mb("CERTIFIED SHOP") + "▪️\n\n"
        "!!" + mb("NEW COLLECTION ") + "!!\n\n"
        "▪️" + mb("EVERY CATEGORY INCLUDES 8 GROUPS!!!")+"\n\n"
        "💥" + mb("BUY FULL PACKAGE AND GET 100+ DAILY NEW UPLOADED GROUPS.") + "\n\n"
        + mb("ONE TIME PAYMENT PERMANENT ACCESS") + "\n\n"
        + mb("NO EXTRA CHARGE NO EXPIRED LINKS") + "\n\n"
        "*" + mb("DAILY NEW VIDEOS UPLOADED") + "✅\n\n"
        + mb("SUPPORT") + f" : {esc(SUPPORT_USERNAME)} Send /Help For more help."
    )


NO_PRODUCTS_TEXT = "\n\n🛒 No products are available right now. Please check back soon!"


# ── Payment page (caption under the QR image) ────────────────────────────────

def payment_caption(order: dict, product: dict, upi_id: str) -> str:
    price = fmt_price(order["total_price"])
    name = esc(order.get("product_name") or product["name"])
    return (
        f"{mb(order.get('product_name') or product['name'])} {mb('AT')} ₹{mb(price)}/-\n"
        "\n"
        f"Product Name: <b>{name}</b>\n"
        f"Product id: <code>{esc(product.get('code') or product['id'])}</code>\n"
        f"Order id: <code>{esc(order['order_code'])}</code>\n"
        "\n"
        f"!!{mono('PAYMENT DETAILS')}!!\n"
        "\n"
        f"💰{mono('PRICE')}: ₹{price}\n"
        f"🏦 {mono('UPI ID')}: <code>{esc(upi_id)}</code>\n"
        "\n"
        f"📌 {mono('AFTER COMPLETE PAYMENT')} → {mono('TAP')} “{mono('I HAVE PAID')}” → "
        f"{mono('SEND YOUR')} UTR ID/ transaction id {mono('THEN SEND PAYMENT SCREENSHOT')} ✅\n"
        "\n"
        f"{mono('YOUR ORDER WILL BE DELIVERED INSTANTLY')}\n"
        f"🎁 {mono('LIFETIME ACCESS')}\n"
        f"🚫 {mono('NO EXTRA CHARGES')}"
    )


# ── Purchase flow messages ───────────────────────────────────────────────────

def utr_prompt(order: dict) -> str:
    return (
        "🔢 <b>Step 1/2 — Send your UTR / Transaction ID</b>\n"
        "\n"
        f"🆔 Order ID: <code>{esc(order['order_code'])}</code>\n"
        f"💰 Amount: <b>{money(order['total_price'])}</b>\n"
        "\n"
        "Send the <b>12-digit UTR number</b> of your payment:\n"
        "• PhonePe → <b>UTR</b>\n"
        "• Google Pay → <b>UPI transaction ID</b>\n"
        "• Paytm → <b>UPI Ref No.</b>\n"
        "\n"
        "Example: <code>412345678901</code>"
    )


def utr_bad_format(errors: int) -> str:
    return (
        "⚠️ <b>That doesn't look like a valid UTR.</b>\n"
        "\n"
        "A UTR is a <b>12-digit number</b> (example: <code>412345678901</code>).\n"
        "Please open your payment app, copy the UTR / UPI reference number and send it again.\n"
        f"<i>(Invalid entries: {errors}/3)</i>"
    )


def verifying_text() -> str:
    return "🔍 <b>Verifying your payment automatically…</b>\nPlease wait a few seconds ⏳"


def verify_failed_retry(attempt: int, max_attempts: int, reason: str) -> str:
    return (
        "Auto Verify: No ❌\n"
        "\n"
        f"{esc(reason)}\n"
        "\n"
        f"Attempt <b>{attempt}/{max_attempts}</b>. Please double-check the UTR and send it again.\n"
        "<i>If you paid just now, wait about 30 seconds before retrying.</i>"
    )


def ask_screenshot(auto_ok: bool, note: str = "") -> str:
    if auto_ok:
        head = (
            "Auto Verify: Yes ✅\n"
            "\n"
            "✅ <b>Your payment was verified automatically!</b>\n"
        )
    else:
        head = (
            "Auto Verify: No ❌\n"
            "\n"
            f"{esc(note) + chr(10) if note else ''}"
            "Don't Worry, Your payment will be checked <b>manually by the owner</b>.\n"
        )
    return (
        head
        + "\n📸 <b>Step 2/2 — Send your payment screenshot</b>\n"
        "Send it as a <b>photo / image</b> only."
    )


ONLY_IMAGE_TEXT = (
    "❌ <b>Please send only an image</b> (photo / screenshot).\n"
    "Text, videos, stickers and other files are not accepted here."
)

NEED_UTR_FIRST_TEXT = "🔢 Please send your <b>UTR / Transaction ID</b> as a text message first then Payment Screenshot Okay."


def manual_pending_user(order: dict) -> str:
    return (
        "Auto Verify: No ❌\n"
        "\n"
        "⏳ <b>Actually Now i Sent to the owner for manual approval</b>\n"
        "\n"
        f"🆔 Order ID: <code>{esc(order['order_code'])}</code>\n"
        f"📦 Product: <b>{esc(order.get('product_name'))}</b>\n"
        f"💰 Amount: <b>{money(order['total_price'])}</b>\n"
        f"🔢 UTR: <code>{esc(order.get('utr') or '-')}</code>\n"
        "\n"
        "Please wait — you will get the owner's response here soon🥰."
    )


def delivered_user(order: dict, key: str, source: str, reapproved: bool = False) -> str:
    if source == "auto":
        head = auto_verify_line(order) + "\n\n✅ <b>Payment verified automatically!</b>"
    else:
        head = (
            auto_verify_line(order) + "\n"
            "Owner Response: Approved ✅"
            + (" <i>(after re-review)</i>" if reapproved else "")
        )
    return (
        f"{head}\n"
        "\n"
        "📬 <b>Order Delivered!</b>\n"
        f"🆔 Order ID: <code>{esc(order['order_code'])}</code>\n"
        f"📦 Product: <b>{esc(order.get('product_name'))}</b>\n"
        "\n"
        "🔑 <b>Here is Your reward:</b>\n"
        f"<code>{esc(key)}</code>\n"
        "\n"
        "<i>Tap the Link to copy it. Enjoy! 🎉</i>"
    )


def approved_no_stock_user(order: dict, source: str) -> str:
    if source == "auto":
        head = auto_verify_line(order) + "\n\n✅ <b>Payment verified automatically!</b>"
    else:
        head = auto_verify_line(order) + "\nOwner Response: Approved ✅"
    return (
        f"{head}\n"
        "\n"
        f"🆔 Order ID: <code>{esc(order['order_code'])}</code>\n"
        f"📦 Product: <b>{esc(order.get('product_name'))}</b>\n"
        "\n"
        "Your payment is confirmed. 🎉 Your Order is being prepared and will be sent to you shortly."
    )


def rejected_user(order: dict) -> str:
    return (
        f"{auto_verify_line(order)}\n"
        "Owner Response: Rejected ❌\n"
        "\n"
        f"🆔 Order ID: <code>{esc(order['order_code'])}</code>\n"
        f"📦 Product: <b>{esc(order.get('product_name'))}</b>\n"
        "\n"
        "Your payment could not be verified, so this order was rejected.\n"
        f"If you believe this is a mistake, contact support: {esc(SUPPORT_USERNAME)}"
    )


# ── Help ─────────────────────────────────────────────────────────────────────

def help_text() -> str:
    return (
        "📖 <b>How to buy — step by step</b>\n"
        "\n"
        "1️⃣ <b>Select the product</b> — send /start and tap the product you want.\n"
        "\n"
        "2️⃣ <b>Pay</b> — scan the QR code or copy the UPI ID shown on the payment page and pay the exact amount.\n"
        "\n"
        "3️⃣ Tap <b>“✅ I Have Paid”</b>.\n"
        "\n"
        "4️⃣ <b>Send your UTR / Transaction ID</b> — the 12-digit reference number from PhonePe, Google Pay or Paytm.\n"
        "\n"
        "5️⃣ <b>Auto verification</b> — the bot checks your payment automatically. You get 2 attempts if the UTR is not found.\n"
        "\n"
        "6️⃣ <b>Send your payment screenshot</b> — image only.\n"
        "\n"
        "7️⃣ <b>Bot response</b>\n"
        "   • <b>Auto Verify: Yes ✅</b> — order approved instantly and your reward is delivered here.\n"
        "   • <b>Auto Verify: No ❌</b> — your order goes to the owner for manual approval. You will receive the owner's response here:\n"
        "      ✅ Approved → reward delivered\n"
        "      ❌ Rejected → order closed\n"
        "\n"
        "8️⃣ <b>Get your reward</b> — your order arrives in this chat. You can see it again anytime in <b>My Orders</b>.\n"
        "\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "ℹ️ Every order has a unique <b>Order ID</b> (7 characters). Keep it for support.\n"
        "ℹ️ Tap <b>“❌ Cancel”</b> on the payment page to cancel before you pay.\n"
        "ℹ️ /myorders — your order history\n"
        f"💬 Support: {esc(SUPPORT_USERNAME)}"
    )


def support_text() -> str:
    return (
        "💬 <b>Support</b>\n"
        "\n"
        "Need help with an order or have a question?\n"
        f"Contact: {esc(SUPPORT_USERNAME)}\n"
        "Please include your <b>Order ID</b>.\n"
        "\n"
        "We typically respond within a few hours. 🙏"
    )


def admin_help_text() -> str:
    return (
        "🛠 <b>Owner commands</b>\n"
        "\n"
        "<b>Orders</b>\n"
        "• <code>/status ORDER_ID</code> — see if an order is pending / approved / rejected\n"
        "• <code>/approval ORDER_ID</code> — final decision on a PENDING or REJECTED order "
        "(asks confirmation, works only once)\n"
        "• <code>/orders</code> — list orders waiting for manual approval\n"
        "• <code>/stats</code> — sales dashboard\n"
        "• <code>/sendkey ORDER_ID KEY</code> — send a key manually\n"
        "\n"
        "<b>Products</b>\n"
        "• <code>/Addproduct Name | Price</code> — add a product (ID is auto-generated, it appears at the TOP of the list)\n"
        "   Example: <code>/Addproduct King Mod — 3 Day | 450</code>\n"
        "• <code>/addkeys PRODUCT_ID</code> — then send keys, one per line\n"
        "• <code>/RemoveProduct PRODUCT_ID</code> — remove a product (asks Yes/No)\n"
        "• <code>/Setprice PRODUCT_ID 99</code> — change price\n"
        "• <code>/Rename PRODUCT_ID New Name</code> — change name\n"
        "\n"
        "<b>Payment settings (apply instantly everywhere)</b>\n"
        "• <code>/Nupi new@upi</code> — change UPI ID\n"
        "• <code>/Nqr https://…/qr.png</code> — change QR image (image link or web page; "
        "or reply to a photo with <code>/Nqr</code>)\n"
        "• <code>/Nqr reset</code> — go back to auto-generated QR\n"
        "\n"
        "• <code>/cancel</code> — cancel a pending add-keys / add-product step"
    )
