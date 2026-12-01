"""
QR / payment-page image helpers.

* Owner can set the QR image with  /Nqr <image-or-webpage-url>  (no restart).
  The image is downloaded once and stored in MongoDB, so the bot keeps working
  even if the original link dies.
* If no QR image was set, a UPI QR (with amount + order ID filled in) is
  generated automatically from the UPI ID.
"""

import io
import logging
import re
from typing import Optional, Tuple
from urllib.parse import quote, urljoin

import httpx
from telegram.error import TelegramError

import models

try:
    import qrcode  # type: ignore
    HAVE_QRCODE = True
except ImportError:  # pragma: no cover
    HAVE_QRCODE = False

logger = logging.getLogger(__name__)

MAX_BYTES = 8 * 1024 * 1024
_UA = "Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36 Chrome/112.0 Mobile Safari/537.36"


def sniff_image(data: bytes) -> Optional[str]:
    """Return the mime type if `data` starts like a JPEG / PNG / WEBP / GIF."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:4] == b"GIF8":
        return "image/gif"
    return None


def _candidate_image_urls(html_text: str, base_url: str) -> list:
    urls = []
    patterns = [
        r'<meta[^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\']',
        r'<img[^>]+src=["\']([^"\']+)["\']',
    ]
    for pat in patterns:
        for m in re.finditer(pat, html_text, flags=re.I):
            src = m.group(1).strip()
            if src.startswith("data:"):
                continue
            full = urljoin(base_url, src)
            if full not in urls:
                urls.append(full)
    return urls[:5]


async def fetch_image_from_url(url: str) -> Tuple[Optional[bytes], Optional[str], str]:
    """
    Download an image from a direct image link OR from a web page that contains
    the image. Returns (bytes, mime, error_message). error_message is "" on success.
    """
    url = url.strip()
    if not re.match(r"^https?://", url, flags=re.I):
        return None, None, "The link must start with http:// or https://"

    async with httpx.AsyncClient(follow_redirects=True, timeout=20, headers={"User-Agent": _UA}) as client:
        async def _get(u: str):
            resp = await client.get(u)
            resp.raise_for_status()
            return resp

        try:
            resp = await _get(url)
        except httpx.HTTPError as exc:
            return None, None, f"Could not open the link ({exc.__class__.__name__})."

        data = resp.content
        if len(data) > MAX_BYTES:
            return None, None, "Image is too large (max 8 MB)."
        mime = sniff_image(data)
        if mime:
            return data, mime, ""

        # Not an image -> maybe a web page that contains the QR image
        ctype = resp.headers.get("content-type", "").lower()
        if "html" in ctype or data.lstrip()[:1] == b"<":
            for cand in _candidate_image_urls(resp.text, str(resp.url)):
                try:
                    r2 = await _get(cand)
                except httpx.HTTPError:
                    continue
                if len(r2.content) > MAX_BYTES:
                    continue
                m2 = sniff_image(r2.content)
                if m2:
                    return r2.content, m2, ""
            return None, None, "I opened the web page but could not find an image on it."
    return None, None, "That link is not an image (use .jpg / .jpeg / .png / .webp or a page containing the image)."


def make_upi_qr(upi_id: str, amount: float, payee: str, order_code: str) -> Optional[bytes]:
    """Generate a UPI payment QR (amount + order ID prefilled). None if qrcode is not installed."""
    if not HAVE_QRCODE:
        return None
    uri = (
        f"upi://pay?pa={quote(upi_id)}&pn={quote(payee)}"
        f"&am={float(amount):.2f}&cu=INR&tn={quote(order_code)}"
    )
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=10, border=3)
    qr.add_data(uri)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# file_id cache so the QR is uploaded only once (re-uploaded after /Nqr)
_cache = {"version": None, "file_id": None}


async def send_payment_page(bot, chat_id: int, caption: str, reply_markup,
                            upi_id: str, amount: float, payee: str, order_code: str):
    """
    Send the payment page: QR image + caption + buttons.
    Falls back to a plain text message if no image can be sent.
    """
    kwargs = dict(chat_id=chat_id, parse_mode="HTML", reply_markup=reply_markup)
    qr = await models.get_qr()

    try:
        if qr:
            version = qr.get("updated_at")
            if _cache["version"] != version:
                _cache["version"], _cache["file_id"] = version, None
            if _cache["file_id"]:
                try:
                    return await bot.send_photo(photo=_cache["file_id"], caption=caption, **kwargs)
                except TelegramError:
                    _cache["file_id"] = None
            msg = await bot.send_photo(photo=io.BytesIO(qr["data"]), caption=caption, **kwargs)
            if msg.photo:
                _cache["file_id"] = msg.photo[-1].file_id
            return msg

        generated = make_upi_qr(upi_id, amount, payee, order_code)
        if generated:
            return await bot.send_photo(photo=io.BytesIO(generated), caption=caption, **kwargs)
    except TelegramError as exc:
        logger.warning("Could not send QR photo, falling back to text: %s", exc)

    return await bot.send_message(text=caption, **kwargs)
