"""
Self-test for the Premium emoji layer, media sender and the new main-menu keyboard.

Run:   python test_premium_emoji.py
Uses the real python-telegram-bot when it is installed, otherwise small stand-ins
(only the parts of PTB this code touches), so it also runs on a machine without PTB.
"""

import asyncio
import os
import sys
import types

os.environ.setdefault("BOT_TOKEN", "123:test")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    import telegram  # noqa: F401
    REAL_PTB = True
except ImportError:
    REAL_PTB = False


def _install_ptb_stubs():
    class TelegramError(Exception):
        pass

    class BadRequest(TelegramError):
        pass

    class MessageEntity:
        CUSTOM_EMOJI = "custom_emoji"

        def __init__(self, type, offset, length, custom_emoji_id=None):
            self.type, self.offset, self.length, self.custom_emoji_id = type, offset, length, custom_emoji_id

    class InlineKeyboardButton:
        def __init__(self, text, url=None, callback_data=None, *, api_kwargs=None):
            self.text, self.url, self.callback_data = text, url, callback_data
            self.api_kwargs = dict(api_kwargs or {})

    class InlineKeyboardMarkup:
        def __init__(self, inline_keyboard):
            self.inline_keyboard = tuple(tuple(r) for r in inline_keyboard)

    class ReplyKeyboardMarkup:
        def __init__(self, *a, **k):
            pass

    class InputMedia:
        def __init__(self, media, caption=None, parse_mode=None, supports_streaming=None):
            self.media, self.caption = media, caption

    class InputMediaPhoto(InputMedia):
        pass

    class InputMediaVideo(InputMedia):
        pass

    class ExtBot:
        calls = []
        fail_when = None            # callable(kwargs) -> raise BadRequest

        async def send_message(self, chat_id, text, parse_mode=None, entities=None, *,
                               reply_markup=None, read_timeout=None):
            ExtBot.calls.append(dict(chat_id=chat_id, text=text, parse_mode=parse_mode,
                                     entities=entities, reply_markup=reply_markup))
            if ExtBot.fail_when and ExtBot.fail_when(ExtBot.calls[-1]):
                raise BadRequest("Bad Request: can't parse entities: custom emoji not allowed")
            return "sent"

    tg = types.ModuleType("telegram")
    tg.InlineKeyboardButton, tg.InlineKeyboardMarkup, tg.MessageEntity = InlineKeyboardButton, InlineKeyboardMarkup, MessageEntity
    tg.InputMediaPhoto, tg.InputMediaVideo, tg.ReplyKeyboardMarkup = InputMediaPhoto, InputMediaVideo, ReplyKeyboardMarkup
    tg.Update = type("Update", (), {})
    err = types.ModuleType("telegram.error")
    err.TelegramError, err.BadRequest = TelegramError, BadRequest
    ext = types.ModuleType("telegram.ext")
    ext.ExtBot, ext.ContextTypes = ExtBot, type("ContextTypes", (), {"DEFAULT_TYPE": object})
    tg.error, tg.ext = err, ext
    sys.modules.update({"telegram": tg, "telegram.error": err, "telegram.ext": ext})


if not REAL_PTB:
    _install_ptb_stubs()

import emoji_config  # noqa: E402
import premium_emoji as pe  # noqa: E402
from telegram import InlineKeyboardButton, InlineKeyboardMarkup  # noqa: E402

EMOJIS = [
    {"placeholder": "❤️‍🔥", "emoji_id": "6129932613688764241"},
    {"placeholder": "🔥", "emoji_id": "5855190238732751076"},
    {"placeholder": "🛍️", "emoji_id": "5373052667671093676"},
    {"placeholder": "1️⃣", "emoji_id": "6129873970205302255"},
    {"placeholder": "✅", "emoji_id": "5390846416530716134"},          # no id -> must stay a normal emoji
]


def check(name, cond):
    print(("PASS  " if cond else "FAIL  ") + name)
    if not cond:
        check.failed += 1


check.failed = 0


def run(coro):
    return asyncio.get_event_loop_policy().new_event_loop().run_until_complete(coro)


# ── UTF-16 ───────────────────────────────────────────────────────────────────
check("utf16: ascii = 1 unit", pe.utf16_length("abc") == 3)
check("utf16: astral emoji = 2 units", pe.utf16_length("🔥") == 2)
check("utf16: fire-heart ZWJ sequence = 5 units", pe.utf16_length("❤️‍🔥") == 5)
check("utf16: math-bold letter = 2 units", pe.utf16_length("𝐇") == 2)

# ── entities: offsets, repeats, multiple, overlap ────────────────────────────
text = "𝐇𝐢 🔥 mid ❤️‍🔥 and 🔥 again 🛍️ ✅ end 1️⃣"
spans = pe.find_spans(text, EMOJIS)
check("5 spans (3 different emojis, 🔥 repeated; ✅ without id ignored)", len(spans) == 5)
u16 = text.encode("utf-16-le")
ok = True
for off, ln, _i, eid in spans:
    piece = u16[off * 2:(off + ln) * 2].decode("utf-16-le")
    expected = {"111": "❤️‍🔥", "222": "🔥", "333": "🛍️", "444": "1️⃣"}[eid]
    ok &= pe._strip_vs(piece) == pe._strip_vs(expected)
check("every entity offset/length slices exactly its emoji (UTF-16)", ok)
check("entities sorted and not overlapping",
      all(a[0] + a[1] <= b[0] for a, b in zip(spans, spans[1:])))
check("🔥 inside ❤️‍🔥 is NOT split off", [s[3] for s in spans].count("222") == 2)
check("no-VS16 variant matches (❤‍🔥 / 🛍)", len(pe.find_spans("❤‍🔥 🛍", EMOJIS)) == 2)
check("no ids configured -> no spans", pe.find_spans("🔥", [{"placeholder": "🔥", "emoji_id": ""}]) == [])
many = pe.find_spans("🔥" * 200, EMOJIS)
check("entity count capped at 90", len(many) == pe.MAX_ENTITIES)

ents = pe.build_custom_emoji_entities("a 🔥 b", EMOJIS)
check("MessageEntity built (offset 2, length 2)",
      len(ents) == 1 and ents[0].offset == 2 and ents[0].length == 2 and ents[0].custom_emoji_id == "222")

# ── HTML ─────────────────────────────────────────────────────────────────────
h = pe.html_with_premium("<b>🛍️ Shop</b> 🔥 <code>🔥 key</code> <pre>🔥</pre> <a href='x'>🔥</a> 🔥", EMOJIS)
check("HTML: normal text converted", h.startswith('<b><tg-emoji emoji-id="333">🛍️</tg-emoji> Shop</b>'))
check("HTML: converted twice outside code/pre/a", h.count("<tg-emoji emoji-id=\"222\">") == 2)
check("HTML: untouched inside <code>", "<code>🔥 key</code>" in h)
check("HTML: untouched inside <pre> and <a>", "<pre>🔥</pre>" in h and ">🔥</a>" in h)
check("HTML: text without placeholders unchanged", pe.html_with_premium("plain ✅ text", EMOJIS) == "plain ✅ text")

# ── buttons ──────────────────────────────────────────────────────────────────
check("button: leading emoji split", pe.split_button_emoji("🔥 Buy now", EMOJIS) == ("Buy now", "222"))
check("button: emoji not leading -> unchanged", pe.split_button_emoji("Buy 🔥", EMOJIS) == ("Buy 🔥", None))
check("button: emoji-only label kept", pe.split_button_emoji("🔥", EMOJIS) == ("🔥", None))

# ── wrapper on the (fake or real) bot ────────────────────────────────────────
ORIGINAL_EMOJIS = emoji_config.PREMIUM_EMOJIS
emoji_config.PREMIUM_EMOJIS = {f"e{i}": e for i, e in enumerate(EMOJIS)}
pe.reload_config()
pe.reset_state()
os.environ["PREMIUM_EMOJI"] = "true"

if not REAL_PTB:
    from telegram.ext import ExtBot
    pe.install()
    pe.install()   # idempotent
    bot = ExtBot()

    ExtBot.calls.clear()
    run(bot.send_message(1, "<b>🛍️ hi</b>", parse_mode="HTML",
                         reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔥 Pay", callback_data="pay")]])))
    c = ExtBot.calls[-1]
    check("wrapper: HTML text premium-ised", '<tg-emoji emoji-id="333">' in c["text"])
    b = c["reply_markup"].inline_keyboard[0][0]
    check("wrapper: button icon set + emoji stripped from label",
          b.text == "Pay" and b.api_kwargs.get("icon_custom_emoji_id") == "222" and b.callback_data == "pay")

    ExtBot.calls.clear()
    run(bot.send_message(1, "plain 🔥 text"))
    c = ExtBot.calls[-1]
    check("wrapper: plain text gets CUSTOM_EMOJI entities", c["entities"] and c["entities"][0].offset == 6)

    ExtBot.calls.clear()
    ExtBot.fail_when = lambda call: "tg-emoji" in (call["text"] or "")
    res = run(bot.send_message(1, "🛍️ hi", parse_mode="HTML"))
    check("fallback: refused -> re-sent with normal emoji", res == "sent" and len(ExtBot.calls) == 2
          and ExtBot.calls[-1]["text"] == "🛍️ hi")
    ExtBot.fail_when = None

    pe.reset_state()
    for _ in range(pe._MAX_FAILURES):
        ExtBot.fail_when = lambda call: "tg-emoji" in (call["text"] or "")
        run(bot.send_message(1, "🛍️ hi", parse_mode="HTML"))
    check("circuit breaker: Premium off after repeated refusals", pe.is_active() is False)
    ExtBot.calls.clear()
    ExtBot.fail_when = None
    run(bot.send_message(1, "🛍️ hi", parse_mode="HTML"))
    check("breaker open: message sent untouched", ExtBot.calls[-1]["text"] == "🛍️ hi")
    pe.reset_state()

    os.environ["PREMIUM_EMOJI"] = "false"
    ExtBot.calls.clear()
    run(bot.send_message(1, "🛍️ hi", parse_mode="HTML"))
    check("PREMIUM_EMOJI=false -> untouched", ExtBot.calls[-1]["text"] == "🛍️ hi")
    os.environ["PREMIUM_EMOJI"] = "true"

# ── media ────────────────────────────────────────────────────────────────────
import media  # noqa: E402
import store_config  # noqa: E402

check("media: placeholders skipped", media.clean_items(store_config.START_MEDIA) == [])
check("media: product placeholders skipped",
      media.media_for_product({"id": 1, "code": "ABCDE", "name": "x"}) == [])
items = media.clean_items([{"url": "https://x.io/a.jpg"}, "https://x.io/v.mp4",
                           {"type": "video", "url": "https://x.io/z"}, {"url": ""}, {"url": "not a link"}])
check("media: type guessed / explicit / junk dropped",
      [i["type"] for i in items] == ["photo", "video", "video"])
store_config.PRODUCT_MEDIA = {7: [{"type": "video", "url": "https://x.io/p7.mp4"}], "K7M2Q": ["https://x.io/k.jpg"]}
store_config.PRODUCT_MEDIA_DEFAULT = [{"url": "https://x.io/default.jpg"}]
check("media: lookup by id", media.media_for_product({"id": 7, "code": "ZZZZZ"})[0]["url"].endswith("p7.mp4"))
check("media: lookup by code", media.media_for_product({"id": 9, "code": "K7M2Q"})[0]["url"].endswith("k.jpg"))
check("media: default fallback", media.media_for_product({"id": 9, "code": "QQQQQ"})[0]["url"].endswith("default.jpg"))


class FakeMsg:
    class _P:
        file_id = "FID"
    photo = [_P()]
    video = None
    animation = None
    document = None


class FakeBot:
    def __init__(self):
        self.log = []

    async def send_media_group(self, chat_id, media, **kw):
        self.log.append(("album", len(media)))
        return [FakeMsg() for _ in media]

    async def send_photo(self, **kw):
        self.log.append(("photo", kw["photo"]))
        return FakeMsg()

    async def send_video(self, **kw):
        self.log.append(("video", kw["video"]))
        return FakeMsg()


fb = FakeBot()
mixed = [{"type": "photo", "url": f"https://x.io/{i}.jpg"} for i in range(11)] + \
        [{"type": "video", "url": "https://x.io/v.mp4"}]
sent = run(media.send_media(fb, 5, mixed, tag="t"))
check("media: 12 items -> album(10) + album(2), all sent", sent == 12 and fb.log == [("album", 10), ("album", 2)])
fb2 = FakeBot()
run(media.send_media(fb2, 5, [{"type": "photo", "url": "https://x.io/0.jpg"}], tag="t2"))
check("media: cached file_id reused for the same link", fb2.log == [("photo", "FID")])
check("media: nothing to send -> 0", run(media.send_media(fb, 5, [], tag="t3")) == 0)

emoji_config.PREMIUM_EMOJIS = ORIGINAL_EMOJIS      # back to the real config
pe.reload_config()

# ── main keyboard (stubbed database layer) ───────────────────────────────────
for name in ("models", "userstore"):
    sys.modules[name] = types.ModuleType(name)
m = sys.modules["models"]


async def _products():
    return [{"id": i, "code": f"C{i}", "name": f"P{i}", "price": 100.0} for i in range(1, 6)]


async def _stock():
    return {1: 3, 2: 0, 3: 1, 4: 1, 5: 2}


m.get_active_products, m.get_stock_counts = _products, _stock
try:
    from handlers import start  # noqa: E402
    kb = run(start.build_main_keyboard()).inline_keyboard
    style = lambda b: (b.api_kwargs or {}).get("style")
    prod_rows, tail = kb[:5], kb[5:]
    check("keyboard: all 5 product buttons are blue", all(style(r[0]) == "primary" for r in prod_rows))
    check("keyboard: out-of-stock product shows 🔴 and noop", prod_rows[1][0].text.startswith("🔴")
          and prod_rows[1][0].callback_data == "noop")
    firsts = [r[0].text.split(" ")[0] for r in prod_rows if r[0].callback_data != "noop"]
    check("keyboard: different emoji on different products", len(set(firsts)) == len(firsts))
    check("keyboard: Buy Multiple Together is green", style(tail[0][0]) == "success" and tail[0][0].callback_data == "multi")
    check("keyboard: My Orders + Support blue", [style(b) for b in tail[1]] == ["primary", "primary"])
    check("keyboard: Payment Proof url + How to Buy callback, blue",
          tail[2][0].url == "https://t.me/TeamNawaab" and tail[2][1].callback_data == "howtobuy"
          and [style(b) for b in tail[2]] == ["primary", "primary"])
    check("keyboard: Admin red url full width",
          len(tail[3]) == 1 and tail[3][0].url == "https://t.me/NawaabContactBot" and style(tail[3][0]) == "danger")
except ImportError as exc:
    print("SKIP  keyboard test (needs the project's dependencies):", exc)

print()
print("ALL TESTS PASSED" if not check.failed else f"{check.failed} TEST(S) FAILED")
sys.exit(1 if check.failed else 0)
