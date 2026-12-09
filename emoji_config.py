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
    "sparkles":        {"placeholder": "✨",  "emoji_id": "6068862112929683303"},
    "hah":             {"placeholder": "🔵",  "emoji_id": "5925033755654754705"},
    "hahty":           {"placeholder": "🔵",  "emoji_id": "5924775434846737124"},
    "hahhjty":         {"placeholder": "🛟",  "emoji_id": "5434148332643558061"},
    "qjqio":           {"placeholder": "✈️",  "emoji_id": "5947480861061417781"},
    "awa":             {"placeholder": "✔️", "emoji_id": "5206607081334906820"},
    "ajajq":           {"placeholder": "💖",  "emoji_id": "6136406830210882173"},
    "aiqia":           {"placeholder": "🔜",  "emoji_id": "5440621591387980068"},
    "yeia":            {"placeholder": "🌎",  "emoji_id": "5807857641841496572"},
    "jwiaia":          {"placeholder": "💸",  "emoji_id": "5807572211199906647"},
    "ywtaz":           {"placeholder": "❤️",  "emoji_id": "6242055415010429981"},
    "kqpan":           {"placeholder": "🗿",  "emoji_id": "6118223626601764479"},
    "nanakka":         {"placeholder": "🙂",  "emoji_id": "6069014146182027058"},
    "wyatab":          {"placeholder": "🖼", "emoji_id": "5974563790958627920"},
    "nwbava":          {"placeholder": "😂",  "emoji_id": "6033109855970004326"},
    "shopping_bags":   {"placeholder": "🛍️", "emoji_id": "5864218290053714610"}, 
    "credit_card":     {"placeholder": "💳",  "emoji_id": "6138682849345150936"},
    "lightning":       {"placeholder": "⚡",  "emoji_id": "6129805465476929485"},
    "robot":           {"placeholder": "🤖",  "emoji_id": "5372981976804366741"},
    "handshake":       {"placeholder": "🤝",  "emoji_id": "6264720734820505831"},
    "camera_flash":    {"placeholder": "📸",  "emoji_id": "5787632606484893320"},
    "arrow_down":      {"placeholder": "⤵️", "emoji_id": "6069131390199273206"},
    "clapper":         {"placeholder": "🎬",  "emoji_id": "5375464961822695044"},
    "speech":          {"placeholder": "💬",  "emoji_id": "6129579597441801084"},
    "lifebuoy":        {"placeholder": "🛟",  "emoji_id": "5195429725299822972"},
    "book_open":       {"placeholder": "📖",  "emoji_id": "5435982738945483816"},
    "bell":            {"placeholder": "🔔",  "emoji_id": "5458603043203327669"},
    "smiling_hearts":  {"placeholder": "🥰",  "emoji_id": "5391054323012608736"},
    "pray":            {"placeholder": "🙏",  "emoji_id": "4907034366569349685"},

    # ── numbers (help steps, plan buttons) ──────────────────────────────────
    "num_1":           {"placeholder": "1️⃣", "emoji_id": "6068639251371663098"},
    "num_2":           {"placeholder": "2️⃣", "emoji_id": "6069114592582179528"},
    "num_3":           {"placeholder": "3️⃣", "emoji_id": "6069000419466551206"},
    "num_4":           {"placeholder": "4️⃣", "emoji_id": "6069068297129696451"},
    "num_5":           {"placeholder": "5️⃣", "emoji_id": "6069030535777232645"},
    "num_6":           {"placeholder": "6️⃣", "emoji_id": "6068602005415273886"},
    "num_7":           {"placeholder": "7️⃣", "emoji_id": "6068803813043608693"},
    "num_8":           {"placeholder": "8️⃣", "emoji_id": "6068884622853282961"},

    # ── status / feedback ───────────────────────────────────────────────────
    "check":           {"placeholder": "✅",  "emoji_id": "5456432998092133477"},
    "cross":           {"placeholder": "❌",  "emoji_id": "5465665476971471368"},
    "x_mark":          {"placeholder": "✖️", "emoji_id": "5985346521103604145"},
    "warning":         {"placeholder": "⚠️", "emoji_id": "5447644880824181073"},
    "info":            {"placeholder": "ℹ️", "emoji_id": "5258503720928288433"},
    "no_entry":        {"placeholder": "⛔",  "emoji_id": "5260293700088511294"},
    "prohibited":      {"placeholder": "🚫",  "emoji_id": "6129840374971112593"},
    "lock":            {"placeholder": "🔒",  "emoji_id": "5296369303661067030"},
    "party":           {"placeholder": "🎉",  "emoji_id": "5461151367559141950"},
    "bulb":            {"placeholder": "💡",  "emoji_id": "5422439311196834318"},
    "red_circle":      {"placeholder": "🔴",  "emoji_id": "5042042652019655612"},
    "green_circle":    {"placeholder": "🟢",  "emoji_id": "5388907487904674520"},
    "orange_circle":   {"placeholder": "🟠",  "emoji_id": "5339390195768774311"},
    "hourglass":       {"placeholder": "⏳",  "emoji_id": "5451732530048802485"},
    "hourglass_done":  {"placeholder": "⌛",  "emoji_id": "5451732530048802485"},
    "clock":           {"placeholder": "🕐",  "emoji_id": "5408910404732595664"},
    "clock_wait":      {"placeholder": "🕓",  "emoji_id": "5408910404732595664"},

    # ── shopping / orders / payment ─────────────────────────────────────────
    "cart":            {"placeholder": "🛒",  "emoji_id": "5431499171045581032"},
    "package":         {"placeholder": "📦",  "emoji_id": "5854908544712707500"},
    "mailbox":         {"placeholder": "📬",  "emoji_id": "5388894010297303730"},
    "money_bag":       {"placeholder": "💰",  "emoji_id": "5836990855981830634"},
    "money_wings":     {"placeholder": "💸",  "emoji_id": "5472030678633684592"},
    "bank":            {"placeholder": "🏦",  "emoji_id": "5264895611517300926"},
    "gift":            {"placeholder": "🎁",  "emoji_id": "5442939099906325301"},
    "key":             {"placeholder": "🔑",  "emoji_id": "5330115548900501467"},
    "label":           {"placeholder": "🏷️", "emoji_id": "5267043297028747220"},
    "receipt":         {"placeholder": "🧾",  "emoji_id": "5444856076954520455"},
    "id_button":       {"placeholder": "🆔",  "emoji_id": "5014902839575577394"},
    "input_numbers":   {"placeholder": "🔢",  "emoji_id": "6323436631428695574"},
    "pushpin":         {"placeholder": "📌",  "emoji_id": "6084717714847306634"},
    "clipboard":       {"placeholder": "📋",  "emoji_id": "5197269100878907942"},
    "memo":            {"placeholder": "📝",  "emoji_id": "5334882760735598374"},
    "search":          {"placeholder": "🔍",  "emoji_id": "5258274739041883702"},
    "search_right":    {"placeholder": "🔎",  "emoji_id": "5258274739041883702"},
    "house":           {"placeholder": "🏠",  "emoji_id": "5465226866321268133"},

    # ── navigation / buttons ────────────────────────────────────────────────
    "back":            {"placeholder": "🔙",  "emoji_id": "5352759161945867747"},
    "next":            {"placeholder": "➡️", "emoji_id": "6264699552041801361"},
    "return":          {"placeholder": "↩️", "emoji_id": "5436118790624518351"},
    "plus":            {"placeholder": "➕",  "emoji_id": "5393194986252542669"},
    "point_down":      {"placeholder": "👇",  "emoji_id": "5231102735817918643"},
    "question":        {"placeholder": "❓",  "emoji_id": "5206479194388713063"},
    "broom":           {"placeholder": "🧹",  "emoji_id": "5472291748220771063"},
    "wastebasket":     {"placeholder": "🗑",  "emoji_id": "5445267414562389170"},

    # ── owner / admin messages ──────────────────────────────────────────────
    "tools":           {"placeholder": "🛠",  "emoji_id": "6332490126135920267"},
    "users":           {"placeholder": "👥",  "emoji_id": "5384356403118886801"},
    "user":            {"placeholder": "👤",  "emoji_id": "5346136537123801643"},
    "chart":           {"placeholder": "📊",  "emoji_id": "5364265190353286344"},
    "loudspeaker":     {"placeholder": "📢",  "emoji_id": "5213391561999526028"},
    "outbox":          {"placeholder": "📤",  "emoji_id": "5433614747381538714"},
    "inbox":           {"placeholder": "📩",  "emoji_id": "5388773789867718019"},
    "crown":           {"placeholder": "👑",  "emoji_id": "5433758796289685818"},   # also the Admin button

    # ── PRODUCT BUTTON EMOJIS (a different one on every product, see pool below) ─
    "fire":            {"placeholder": "🔥",  "emoji_id": "6129932613688764241"},
    "diamond":         {"placeholder": "💎",  "emoji_id": "6129913342170506824"},
    "rocket":          {"placeholder": "🚀",  "emoji_id": "5188481279963715781"},
    "target":          {"placeholder": "🎯",  "emoji_id": "5310278924616356636"},
    "star":            {"placeholder": "🌟",  "emoji_id": "5438496463044752972"},
    "gamepad":         {"placeholder": "🎮",  "emoji_id": "5262932983261699334"},
    "trophy":          {"placeholder": "🏆",  "emoji_id": "5316979941181496594"},
    "explosion":       {"placeholder": "💥",  "emoji_id": "5276032951342088188"},
    "unicorn":         {"placeholder": "🦄",  "emoji_id": "5413625003218313783"},
    "rainbow":         {"placeholder": "🌈",  "emoji_id": "5258269142699489886"},
    "dice":            {"placeholder": "🎲",  "emoji_id": "5972061723400605896"},
    "sunglasses":      {"placeholder": "😎",  "emoji_id": "5325559344513691205"},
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
