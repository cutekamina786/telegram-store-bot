"""
Central Premium (custom) emoji configuration.

HOW IT WORKS
------------
Every entry below is   name -> {"placeholder": <normal emoji>, "emoji_id": <custom emoji id>}

* The bot keeps using the normal emoji everywhere in its texts and buttons.
* If an entry has a real numeric "emoji_id", every place where that normal emoji appears
  (messages, captions, welcome / help text, button icons) is shown as the Premium emoji.
* If "emoji_id" is empty ("") the normal emoji is shown. Nothing breaks.

TO ADD YOUR PREMIUM EMOJI
-------------------------
Put the custom emoji ID between the quotes:
    "emoji_id": "6129932613688764241"
Restart the bot. That's all. Do NOT invent IDs - an empty string is always safe.

WHO CAN SEND PREMIUM EMOJI (Telegram Bot API 9.4+)
--------------------------------------------------
Bots can use custom emoji in messages they send directly to private chats / groups when the
account that OWNS the bot (the one that created it in @BotFather) has Telegram Premium,
or when the bot bought extra usernames on Fragment. A personal String Session is NOT needed.
If Telegram refuses a message, the bot automatically re-sends it with normal emoji.

Switch Premium emoji off completely (keep normal emoji) with the env variable:
    PREMIUM_EMOJI=false
"""

PREMIUM_EMOJIS = {
    # ── your supplied emoji (used in the welcome text) ──────────────────────
    "fire_heart":      {"placeholder": "❤️‍🔥", "emoji_id": "6129932613688764241"},

    # ── welcome / help text ─────────────────────────────────────────────────
    "sparkles":        {"placeholder": "✨",  "emoji_id": ""},
    "shopping_bags":   {"placeholder": "🛍️", "emoji_id": ""},
    "credit_card":     {"placeholder": "💳",  "emoji_id": ""},
    "lightning":       {"placeholder": "⚡",  "emoji_id": ""},
    "robot":           {"placeholder": "🤖",  "emoji_id": ""},
    "handshake":       {"placeholder": "🤝",  "emoji_id": ""},
    "camera_flash":    {"placeholder": "📸",  "emoji_id": ""},
    "arrow_down":      {"placeholder": "⤵️", "emoji_id": ""},
    "clapper":         {"placeholder": "🎬",  "emoji_id": ""},
    "speech":          {"placeholder": "💬",  "emoji_id": ""},
    "lifebuoy":        {"placeholder": "🛟",  "emoji_id": ""},
    "book_open":       {"placeholder": "📖",  "emoji_id": ""},
    "bell":            {"placeholder": "🔔",  "emoji_id": ""},
    "smiling_hearts":  {"placeholder": "🥰",  "emoji_id": ""},
    "pray":            {"placeholder": "🙏",  "emoji_id": ""},

    # ── numbers (help steps, plan buttons) ──────────────────────────────────
    "num_1":           {"placeholder": "1️⃣", "emoji_id": ""},
    "num_2":           {"placeholder": "2️⃣", "emoji_id": ""},
    "num_3":           {"placeholder": "3️⃣", "emoji_id": ""},
    "num_4":           {"placeholder": "4️⃣", "emoji_id": ""},
    "num_5":           {"placeholder": "5️⃣", "emoji_id": ""},
    "num_6":           {"placeholder": "6️⃣", "emoji_id": ""},
    "num_7":           {"placeholder": "7️⃣", "emoji_id": ""},
    "num_8":           {"placeholder": "8️⃣", "emoji_id": ""},

    # ── status / feedback ───────────────────────────────────────────────────
    "check":           {"placeholder": "✅",  "emoji_id": "5456432998092133477"},
    "cross":           {"placeholder": "❌",  "emoji_id": "5465665476971471368"},
    "x_mark":          {"placeholder": "✖️", "emoji_id": ""},
    "warning":         {"placeholder": "⚠️", "emoji_id": ""},
    "info":            {"placeholder": "ℹ️", "emoji_id": ""},
    "no_entry":        {"placeholder": "⛔",  "emoji_id": ""},
    "prohibited":      {"placeholder": "🚫",  "emoji_id": ""},
    "lock":            {"placeholder": "🔒",  "emoji_id": ""},
    "party":           {"placeholder": "🎉",  "emoji_id": ""},
    "bulb":            {"placeholder": "💡",  "emoji_id": ""},
    "red_circle":      {"placeholder": "🔴",  "emoji_id": "5042042652019655612"},
    "green_circle":    {"placeholder": "🟢",  "emoji_id": "5388907487904674520"},
    "orange_circle":   {"placeholder": "🟠",  "emoji_id": ""},
    "hourglass":       {"placeholder": "⏳",  "emoji_id": ""},
    "hourglass_done":  {"placeholder": "⌛",  "emoji_id": ""},
    "clock":           {"placeholder": "🕐",  "emoji_id": "5408910404732595664"},
    "clock_wait":      {"placeholder": "🕓",  "emoji_id": "5408910404732595664"},

    # ── shopping / orders / payment ─────────────────────────────────────────
    "cart":            {"placeholder": "🛒",  "emoji_id": "5431499171045581032"},
    "package":         {"placeholder": "📦",  "emoji_id": ""},
    "mailbox":         {"placeholder": "📬",  "emoji_id": ""},
    "money_bag":       {"placeholder": "💰",  "emoji_id": ""},
    "money_wings":     {"placeholder": "💸",  "emoji_id": ""},
    "bank":            {"placeholder": "🏦",  "emoji_id": ""},
    "gift":            {"placeholder": "🎁",  "emoji_id": ""},
    "key":             {"placeholder": "🔑",  "emoji_id": ""},
    "label":           {"placeholder": "🏷️", "emoji_id": "5267043297028747220"},
    "receipt":         {"placeholder": "🧾",  "emoji_id": ""},
    "id_button":       {"placeholder": "🆔",  "emoji_id": ""},
    "input_numbers":   {"placeholder": "🔢",  "emoji_id": ""},
    "pushpin":         {"placeholder": "📌",  "emoji_id": ""},
    "clipboard":       {"placeholder": "📋",  "emoji_id": ""},
    "memo":            {"placeholder": "📝",  "emoji_id": ""},
    "search":          {"placeholder": "🔍",  "emoji_id": ""},
    "search_right":    {"placeholder": "🔎",  "emoji_id": ""},
    "house":           {"placeholder": "🏠",  "emoji_id": ""},

    # ── navigation / buttons ────────────────────────────────────────────────
    "back":            {"placeholder": "🔙",  "emoji_id": "5352759161945867747"},
    "next":            {"placeholder": "➡️", "emoji_id": ""},
    "return":          {"placeholder": "↩️", "emoji_id": ""},
    "plus":            {"placeholder": "➕",  "emoji_id": ""},
    "point_down":      {"placeholder": "👇",  "emoji_id": ""},
    "question":        {"placeholder": "❓",  "emoji_id": ""},
    "broom":           {"placeholder": "🧹",  "emoji_id": ""},
    "wastebasket":     {"placeholder": "🗑",  "emoji_id": ""},

    # ── owner / admin messages ──────────────────────────────────────────────
    "tools":           {"placeholder": "🛠",  "emoji_id": ""},
    "users":           {"placeholder": "👥",  "emoji_id": ""},
    "user":            {"placeholder": "👤",  "emoji_id": ""},
    "chart":           {"placeholder": "📊",  "emoji_id": ""},
    "loudspeaker":     {"placeholder": "📢",  "emoji_id": ""},
    "outbox":          {"placeholder": "📤",  "emoji_id": ""},
    "inbox":           {"placeholder": "📩",  "emoji_id": ""},
    "crown":           {"placeholder": "👑",  "emoji_id": ""},   # also the Admin button

    # ── PRODUCT BUTTON EMOJIS (a different one on every product, see pool below) ─
    "fire":            {"placeholder": "🔥",  "emoji_id": "6129932613688764241"},
    "diamond":         {"placeholder": "💎",  "emoji_id": "6129913342170506824"},
    "rocket":          {"placeholder": "🚀",  "emoji_id": ""},
    "target":          {"placeholder": "🎯",  "emoji_id": ""},
    "star":            {"placeholder": "🌟",  "emoji_id": ""},
    "gamepad":         {"placeholder": "🎮",  "emoji_id": ""},
    "trophy":          {"placeholder": "🏆",  "emoji_id": ""},
    "explosion":       {"placeholder": "💥",  "emoji_id": ""},
    "unicorn":         {"placeholder": "🦄",  "emoji_id": ""},
    "rainbow":         {"placeholder": "🌈",  "emoji_id": ""},
    "dice":            {"placeholder": "🎲",  "emoji_id": ""},
    "sunglasses":      {"placeholder": "😎",  "emoji_id": ""},
}

# Product buttons take these emojis one after another (product id decides which one),
# so neighbouring products always look different. Names refer to PREMIUM_EMOJIS above.
PRODUCT_EMOJI_POOL = [
    "fire", "diamond", "crown", "rocket", "target", "star",
    "gamepad", "trophy", "explosion", "unicorn", "rainbow", "dice", "sunglasses",
]

# Want one special emoji for one product?  key = product code (e.g. "K7M2Q"), product id (number)
# or the exact product name  ->  value = a name from PREMIUM_EMOJIS.   Example:
#     PRODUCT_EMOJI_OVERRIDES = {"K7M2Q": "diamond", 3: "fire"}
PRODUCT_EMOJI_OVERRIDES = {}

# The emoji shown on a product that is out of stock (and the one for in stock if you prefer
# one fixed emoji instead of the pool: set PRODUCT_EMOJI_POOL = ["green_circle"]).
OUT_OF_STOCK_EMOJI = "red_circle"


def placeholder_of(name: str, default: str = "") -> str:
    """Normal emoji of an entry name (used by the product buttons)."""
    entry = PREMIUM_EMOJIS.get(name)
    return entry["placeholder"] if entry else default
