"""
Sends the configured images / videos (store_config.py) before the menu / a product screen.

* Placeholders (anything containing "PLACEHOLDER") and empty links are skipped silently.
* Photos + videos go out as albums; one failing link never blocks the shopping flow.
* After the first successful send, Telegram's file_id is remembered, so the next users get
  the media instantly (no new download from your link).
"""

import asyncio
import logging
import re
from typing import Any, Dict, List, Optional

from telegram import InputMediaPhoto, InputMediaVideo
from telegram.error import TelegramError

import store_config

logger = logging.getLogger(__name__)

ALBUM_SIZE = 10
_TIMEOUT = 120                         # Telegram downloads the file from your link: give it time
_PHOTO_EXT = (".jpg", ".jpeg", ".png", ".webp")
_VIDEO_EXT = (".mp4", ".mov", ".mkv", ".webm", ".m4v")
_FILE_ID = re.compile(r"^[A-Za-z0-9_\-]{20,}$")

_file_ids: Dict[tuple, str] = {}       # (type, url) -> Telegram file_id
_busy: set = set()                     # (chat_id, tag) currently being sent (double-tap guard)
_warned: set = set()


# ── cleaning ─────────────────────────────────────────────────────────────────

def _guess_type(url: str) -> str:
    path = url.split("?", 1)[0].lower()
    if path.endswith(_VIDEO_EXT):
        return "video"
    if path.endswith(".gif"):
        return "animation"
    return "photo"


def clean_items(items) -> List[Dict[str, Any]]:
    """Valid entries only: [{'type', 'url', 'caption'}]."""
    clean = []
    for raw in items or []:
        entry = {"url": raw} if isinstance(raw, str) else dict(raw or {})
        url = str(entry.get("url") or "").strip()
        if not url or "placeholder" in url.lower():
            continue
        if not (url.lower().startswith(("http://", "https://")) or _FILE_ID.match(url)):
            if url not in _warned:
                _warned.add(url)
                logger.warning("Media skipped (not a link / file_id): %r", url[:80])
            continue
        kind = str(entry.get("type") or "").lower() or _guess_type(url)
        if kind not in ("photo", "video", "animation", "document"):
            kind = _guess_type(url)
        clean.append({"type": kind, "url": url, "caption": entry.get("caption")})
    return clean


def media_for_product(product: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The product's own media (by code, id or name), else the default list. Cleaned."""
    table = getattr(store_config, "PRODUCT_MEDIA", {}) or {}
    pid = product.get("id")
    keys = [product.get("code"), pid, str(pid), product.get("name")]
    if isinstance(product.get("code"), str):
        keys.append(product["code"].upper())
    for key in keys:
        if key is not None and key in table:
            items = clean_items(table[key])
            if items:
                return items
    return clean_items(getattr(store_config, "PRODUCT_MEDIA_DEFAULT", []))


# ── sending ──────────────────────────────────────────────────────────────────

def _source(item: Dict[str, Any]) -> str:
    return _file_ids.get((item["type"], item["url"]), item["url"])


def _remember(item: Dict[str, Any], message) -> None:
    try:
        if item["type"] == "photo" and message.photo:
            file_id = message.photo[-1].file_id
        elif item["type"] == "video" and message.video:
            file_id = message.video.file_id
        elif item["type"] == "animation" and message.animation:
            file_id = message.animation.file_id
        elif item["type"] == "document" and message.document:
            file_id = message.document.file_id
        else:
            return
        _file_ids[(item["type"], item["url"])] = file_id
    except Exception:  # caching is only an optimisation
        pass


async def _send_one(bot, chat_id: int, item: Dict[str, Any]) -> bool:
    method = {"photo": "send_photo", "video": "send_video",
              "animation": "send_animation", "document": "send_document"}[item["type"]]
    kwargs = {"chat_id": chat_id, item["type"]: _source(item),
              "read_timeout": _TIMEOUT, "write_timeout": _TIMEOUT}
    if item.get("caption"):
        kwargs.update(caption=item["caption"], parse_mode="HTML")
    if item["type"] == "video":
        kwargs["supports_streaming"] = True
    try:
        message = await getattr(bot, method)(**kwargs)
    except TelegramError as exc:
        logger.warning("Could not send %s %s to %s: %s", item["type"], item["url"][:80], chat_id, exc)
        _file_ids.pop((item["type"], item["url"]), None)
        return False
    _remember(item, message)
    return True


async def _send_album(bot, chat_id: int, chunk: List[Dict[str, Any]]) -> int:
    """Send 2-10 photos / videos as one album. Falls back to one-by-one if the album fails."""
    medias = []
    for n, item in enumerate(chunk):
        extra = {}
        if n == 0 and item.get("caption"):
            extra = {"caption": item["caption"], "parse_mode": "HTML"}
        if item["type"] == "photo":
            medias.append(InputMediaPhoto(_source(item), **extra))
        else:
            medias.append(InputMediaVideo(_source(item), supports_streaming=True, **extra))
    try:
        messages = await bot.send_media_group(
            chat_id=chat_id, media=medias, read_timeout=_TIMEOUT, write_timeout=_TIMEOUT)
    except TelegramError as exc:
        logger.warning("Album failed for %s (%s) - sending one by one.", chat_id, exc)
        for item in chunk:
            _file_ids.pop((item["type"], item["url"]), None)
        return sum([1 for item in chunk if await _send_one(bot, chat_id, item)])
    for item, message in zip(chunk, messages):
        _remember(item, message)
    return len(chunk)


async def send_media(bot, chat_id: int, items, tag: str = "media") -> int:
    """
    Send the images / videos, in order. Returns how many were sent (0 = nothing to send / all failed,
    -1 = the same chat + tag is already being sent - a double tap). Never raises.
    """
    clean = clean_items(items)
    if not clean:
        return 0
    key = (chat_id, tag)
    if key in _busy:
        return -1
    _busy.add(key)
    sent = 0
    try:
        i = 0
        while i < len(clean):
            if clean[i]["type"] in ("photo", "video"):
                j = i
                while j < len(clean) and j - i < ALBUM_SIZE and clean[j]["type"] in ("photo", "video"):
                    j += 1
                chunk = clean[i:j]
                sent += await _send_album(bot, chat_id, chunk) if len(chunk) > 1 \
                    else int(await _send_one(bot, chat_id, chunk[0]))
                i = j
            else:
                sent += int(await _send_one(bot, chat_id, clean[i]))
                i += 1
            await asyncio.sleep(0)
    except Exception:  # the shopping flow must go on
        logger.exception("send_media crashed for chat %s", chat_id)
    finally:
        _busy.discard(key)
    return sent
