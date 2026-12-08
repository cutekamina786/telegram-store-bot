"""
Telegram Premium (custom) emoji support for the python-telegram-bot store bot.

* Works with the normal BOT TOKEN client. No personal String Session is needed.
* Settings live in emoji_config.py (placeholder emoji -> custom emoji id).
* Every bot message that contains a configured placeholder emoji is sent with the Premium emoji:
    - HTML texts (parse_mode="HTML", used by this whole bot)  -> <tg-emoji emoji-id="..."> tags
    - plain texts                                              -> MessageEntity(CUSTOM_EMOJI) with
                                                                  correct UTF-16 offsets / lengths
    - inline buttons: a LEADING emoji becomes the button icon (icon_custom_emoji_id)
* If Telegram refuses the Premium version, the message is re-sent with the normal emoji.
* Existing handlers are untouched: install() wraps the bot's send / edit methods once.

Env:  PREMIUM_EMOJI=false   -> keep normal emoji everywhere (default: true)
"""

import functools
import inspect
import logging
import os
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

import emoji_config

try:  # real python-telegram-bot
    from telegram.error import BadRequest
except ImportError:  # pragma: no cover - lets the pure helpers be imported without PTB
    class BadRequest(Exception):  # type: ignore
        pass

logger = logging.getLogger(__name__)

VS16 = "\ufe0f"        # emoji presentation selector
ZWJ = "\u200d"         # zero width joiner (❤️‍🔥 = ❤ + VS16 + ZWJ + 🔥)
KEYCAP = "\u20e3"      # 1️⃣ = 1 + VS16 + KEYCAP

MAX_ENTITIES = 90      # Telegram allows 100 entities per message; keep a safety margin
_MAX_FAILURES = 5      # this many Telegram refusals in a row -> Premium emoji switched off
_ERROR_HINTS = ("emoji", "entit", "icon", "document_invalid", "custom", "button")


# ─────────────────────────────────────────────────────────────────────────────
# UTF-16 helpers
# ─────────────────────────────────────────────────────────────────────────────

def utf16_length(text: str) -> int:
    """Telegram counts offsets / lengths in UTF-16 code units (an astral emoji = 2 units)."""
    return len(text.encode("utf-16-le")) // 2


# ─────────────────────────────────────────────────────────────────────────────
# Config -> compiled matcher
# ─────────────────────────────────────────────────────────────────────────────

def _valid_id(value: Any) -> str:
    text = str(value).strip() if value is not None else ""
    return text if text.isdigit() else ""


def _strip_vs(text: str) -> str:
    return text.replace(VS16, "")


def _placeholder_regex(placeholder: str) -> str:
    """Regex for one placeholder; the variation selector (FE0F) is optional everywhere."""
    parts = []
    for ch in placeholder:
        if ch == VS16:
            continue
        parts.append(re.escape(ch))
        if ch not in (ZWJ, KEYCAP):
            parts.append(VS16 + "?")
    return "".join(parts)


def compile_emojis(emojis: Sequence[Dict[str, Any]]):
    """
    emojis = [{"placeholder": "🔥", "emoji_id": "123"}, ...]
    Returns (compiled_regex_or_None, {placeholder_without_FE0F: emoji_id}).
    Entries without a numeric emoji_id are ignored. Longest placeholders are tried first,
    and a match never starts / ends inside a ZWJ sequence.
    """
    ids: Dict[str, str] = {}
    for item in emojis:
        placeholder = item.get("placeholder") or ""
        emoji_id = _valid_id(item.get("emoji_id"))
        if placeholder and emoji_id:
            ids[_strip_vs(placeholder)] = emoji_id      # duplicate placeholder: last one wins
    if not ids:
        return None, {}
    ordered = sorted(ids, key=len, reverse=True)
    body = "|".join(_placeholder_regex(p) for p in ordered)
    pattern = re.compile(f"(?<!{ZWJ})(?:{body})(?![{VS16}{ZWJ}])")
    return pattern, ids


_cache: Dict[str, Any] = {}


def configured_emojis() -> List[Dict[str, str]]:
    """All entries of emoji_config.PREMIUM_EMOJIS as a list."""
    return [dict(v) for v in emoji_config.PREMIUM_EMOJIS.values()]


def _matcher(emojis: Optional[Sequence[Dict[str, Any]]] = None):
    if emojis is not None:
        return compile_emojis(emojis)
    if "m" not in _cache:
        _cache["m"] = compile_emojis(configured_emojis())
    return _cache["m"]


def reload_config() -> None:
    """Forget the compiled matcher (after emoji_config was changed at runtime / in tests)."""
    _cache.clear()


def has_premium_ids() -> bool:
    return _matcher()[0] is not None


# ─────────────────────────────────────────────────────────────────────────────
# Entities (plain text messages)
# ─────────────────────────────────────────────────────────────────────────────

def find_spans(text: str, emojis: Optional[Sequence[Dict[str, Any]]] = None) -> List[Tuple[int, int, int, str]]:
    """
    Every placeholder occurrence (repeated ones too) as
    (utf16_offset, utf16_length, python_index, emoji_id) - sorted, never overlapping.
    """
    pattern, ids = _matcher(emojis)
    if not pattern or not text:
        return []
    spans = []
    offset = 0           # running UTF-16 offset
    last = 0             # python index up to which `offset` is valid
    for match in pattern.finditer(text):
        offset += utf16_length(text[last:match.start()])
        length = utf16_length(match.group(0))
        spans.append((offset, length, match.start(), ids[_strip_vs(match.group(0))]))
        offset += length
        last = match.end()
        if len(spans) >= MAX_ENTITIES:
            break
    return spans


def build_custom_emoji_entities(text: str, emojis: Optional[Sequence[Dict[str, Any]]] = None) -> list:
    """PTB MessageEntity list (type CUSTOM_EMOJI) for a plain text message."""
    from telegram import MessageEntity
    return [
        MessageEntity(type=MessageEntity.CUSTOM_EMOJI, offset=off, length=ln, custom_emoji_id=eid)
        for off, ln, _idx, eid in find_spans(text, emojis)
    ]


# ─────────────────────────────────────────────────────────────────────────────
# HTML texts  ->  <tg-emoji emoji-id="..">🔥</tg-emoji>
# ─────────────────────────────────────────────────────────────────────────────

_TAG_SPLIT = re.compile(r"(<[^>]*>)")
_TAG_NAME = re.compile(r"^<\s*(/?)\s*([A-Za-z][\w-]*)")
_NO_EMOJI_INSIDE = {"code", "pre", "a", "tg-emoji"}   # Telegram does not allow emoji entities in these


def html_with_premium(text: str, emojis: Optional[Sequence[Dict[str, Any]]] = None) -> str:
    """Replace configured placeholder emoji of an HTML text by <tg-emoji> tags."""
    pattern, ids = _matcher(emojis)
    if not pattern or not text:
        return text
    out: List[str] = []
    skip = 0
    count = 0
    for part in _TAG_SPLIT.split(text):
        if part.startswith("<") and part.endswith(">"):
            m = _TAG_NAME.match(part)
            if m and m.group(2).lower() in _NO_EMOJI_INSIDE:
                skip = max(0, skip - 1) if m.group(1) else skip + 1
            out.append(part)
            continue
        if skip or count >= MAX_ENTITIES or not part:
            out.append(part)
            continue

        def repl(match):
            nonlocal count
            if count >= MAX_ENTITIES:
                return match.group(0)
            count += 1
            return f'<tg-emoji emoji-id="{ids[_strip_vs(match.group(0))]}">{match.group(0)}</tg-emoji>'

        out.append(pattern.sub(repl, part))
    return "".join(out)


# ─────────────────────────────────────────────────────────────────────────────
# Inline buttons: a leading emoji becomes the button icon
# ─────────────────────────────────────────────────────────────────────────────

def split_button_emoji(label: str, emojis: Optional[Sequence[Dict[str, Any]]] = None):
    """'🔥 Buy now' -> ('Buy now', '<emoji id>').  No Premium id / no leading emoji -> (label, None)."""
    pattern, ids = _matcher(emojis)
    if not pattern or not label:
        return label, None
    match = pattern.match(label)
    if not match:
        return label, None
    rest = label[match.end():].lstrip()
    if not rest:                       # a button that is only an emoji keeps its text
        return label, None
    return rest, ids[_strip_vs(match.group(0))]


def _premium_button(button):
    from telegram import InlineKeyboardButton
    if button.callback_data is None and button.url is None:
        return button                   # other button kinds (web app, login ...) stay untouched
    api = dict(getattr(button, "api_kwargs", None) or {})
    if "icon_custom_emoji_id" in api or getattr(button, "icon_custom_emoji_id", None):
        return button
    text, emoji_id = split_button_emoji(button.text)
    if not emoji_id:
        return button
    style = getattr(button, "style", None)          # newer PTB keeps `style` as a real field
    if style and "style" not in api:
        api["style"] = style
    api["icon_custom_emoji_id"] = emoji_id
    return InlineKeyboardButton(text, callback_data=button.callback_data, url=button.url, api_kwargs=api)


def transform_markup(markup):
    """InlineKeyboardMarkup with Premium icons on its buttons (same object if nothing changes)."""
    from telegram import InlineKeyboardMarkup
    if not isinstance(markup, InlineKeyboardMarkup) or not has_premium_ids():
        return markup
    changed = False
    rows = []
    for row in markup.inline_keyboard:
        new_row = []
        for button in row:
            new_button = _premium_button(button)
            changed = changed or new_button is not button
            new_row.append(new_button)
        rows.append(new_row)
    return InlineKeyboardMarkup(rows) if changed else markup


# ─────────────────────────────────────────────────────────────────────────────
# On / off switch and automatic fallback
# ─────────────────────────────────────────────────────────────────────────────

class _State:
    failures = 0
    disabled = False


def env_enabled() -> bool:
    return os.environ.get("PREMIUM_EMOJI", "true").strip().lower() not in ("0", "false", "no", "off")


def is_active() -> bool:
    return env_enabled() and not _State.disabled and has_premium_ids()


def reset_state() -> None:
    _State.failures = 0
    _State.disabled = False


def _note_success() -> None:
    _State.failures = 0


def _note_failure(exc: Exception) -> None:
    _State.failures += 1
    logger.warning("Premium emoji refused by Telegram (%s) - sent with normal emoji instead.", exc)
    if _State.failures >= _MAX_FAILURES:
        _State.disabled = True
        logger.error(
            "Premium emoji switched OFF after %d refusals in a row. The owner account of this bot "
            "needs Telegram Premium (or the bot needs a Fragment username), and every emoji_id must "
            "be a valid custom emoji id. Restart the bot after fixing it.", _MAX_FAILURES)


def _looks_like_emoji_error(exc: Exception) -> bool:
    message = str(exc).lower()
    return "not modified" not in message and any(hint in message for hint in _ERROR_HINTS)


# ─────────────────────────────────────────────────────────────────────────────
# Wrapping the bot's send / edit methods (done once from bot.py)
# ─────────────────────────────────────────────────────────────────────────────

# method name -> (text argument, entities argument)
_METHODS = {
    "send_message": ("text", "entities"),
    "edit_message_text": ("text", "entities"),
    "send_photo": ("caption", "caption_entities"),
    "send_video": ("caption", "caption_entities"),
    "send_animation": ("caption", "caption_entities"),
    "send_document": ("caption", "caption_entities"),
    "send_audio": ("caption", "caption_entities"),
    "send_voice": ("caption", "caption_entities"),
    "edit_message_caption": ("caption", "caption_entities"),
}


def _premiumize(bound, sig, text_arg: str, ent_arg: str) -> bool:
    """Rewrite text / entities / buttons inside `bound`. True if anything changed."""
    args = bound.arguments
    changed = False

    text = args.get(text_arg)
    if isinstance(text, str) and text:
        mode = args.get("parse_mode")
        mode = mode.upper() if isinstance(mode, str) else None
        if mode == "HTML":
            new_text = html_with_premium(text)
            if new_text != text:
                args[text_arg] = new_text
                changed = True
        elif mode is None and ent_arg in sig.parameters and not args.get(ent_arg):
            entities = build_custom_emoji_entities(text)
            if entities:
                args[ent_arg] = entities
                changed = True

    markup = args.get("reply_markup")
    if markup is not None:
        new_markup = transform_markup(markup)
        if new_markup is not markup:
            args["reply_markup"] = new_markup
            changed = True
    return changed


def _make_wrapper(original, text_arg: str, ent_arg: str):
    sig = inspect.signature(original)

    @functools.wraps(original)
    async def wrapper(self, *args, **kwargs):
        if not is_active():
            return await original(self, *args, **kwargs)
        try:
            bound = sig.bind(self, *args, **kwargs)
            changed = _premiumize(bound, sig, text_arg, ent_arg)
        except Exception as exc:  # never let the emoji layer break a message
            logger.debug("Premium emoji skipped (%s)", exc)
            changed = False
        if not changed:
            return await original(self, *args, **kwargs)
        try:
            result = await original(*bound.args, **bound.kwargs)
        except BadRequest as exc:
            if not _looks_like_emoji_error(exc):
                raise
            _note_failure(exc)
            return await original(self, *args, **kwargs)      # same message, normal emoji
        _note_success()
        return result

    wrapper._premium_wrapped = True  # type: ignore[attr-defined]
    return wrapper


def install() -> None:
    """Wrap ExtBot's send / edit methods (idempotent). Call once before the bot starts."""
    from telegram.ext import ExtBot
    patched = []
    for name, (text_arg, ent_arg) in _METHODS.items():
        original = getattr(ExtBot, name, None)
        if original is None or getattr(original, "_premium_wrapped", False):
            continue
        setattr(ExtBot, name, _make_wrapper(original, text_arg, ent_arg))
        patched.append(name)
    ids = len(compile_emojis(configured_emojis())[1])
    if not env_enabled():
        logger.info("Premium emoji: OFF (PREMIUM_EMOJI=false) - normal emoji everywhere.")
    elif not ids:
        logger.info("Premium emoji: no emoji_id set in emoji_config.py yet - normal emoji everywhere.")
    else:
        logger.info("Premium emoji: ON (%d emoji ids configured, %d bot methods wrapped).", ids, len(patched))


# ─────────────────────────────────────────────────────────────────────────────
# Optional: send one plain-text message with explicit emoji (the reusable helper)
# ─────────────────────────────────────────────────────────────────────────────

async def send_premium_message(bot, chat_id, text: str, emojis: Optional[Sequence[Dict[str, Any]]] = None, **kwargs):
    """
    send_message() with MessageEntity(CUSTOM_EMOJI) built from `emojis`
    ([{"placeholder": "❤️‍🔥", "emoji_id": "..."}, ...], default = emoji_config).
    Falls back to the normal emoji if Telegram refuses the entities.
    """
    entities = build_custom_emoji_entities(text, emojis) if env_enabled() else []
    if entities:
        try:
            return await bot.send_message(chat_id=chat_id, text=text, entities=entities, **kwargs)
        except BadRequest as exc:
            if not _looks_like_emoji_error(exc):
                raise
            _note_failure(exc)
    return await bot.send_message(chat_id=chat_id, text=text, **kwargs)
