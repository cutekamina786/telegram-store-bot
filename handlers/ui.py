"""Small UI helpers shared by all handlers."""

from telegram import InlineKeyboardButton


def btn(text: str, data: str, style: str = None) -> InlineKeyboardButton:
    """
    Inline callback button. `style` = "success" (green) / "danger" (red) / "primary" (blue).
    Coloured buttons need a Telegram app updated after Feb 2026; older apps simply
    show a normal button (the ✅ / ❌ emoji still tells the story).
    """
    if style:
        try:
            return InlineKeyboardButton(text, callback_data=data, api_kwargs={"style": style})
        except TypeError:  # very old PTB without api_kwargs
            pass
    return InlineKeyboardButton(text, callback_data=data)


def url_btn(text: str, url: str, style: str = None) -> InlineKeyboardButton:
    """Inline URL button (opens a link). Same `style` colours as btn()."""
    if style:
        try:
            return InlineKeyboardButton(text, url=url, api_kwargs={"style": style})
        except TypeError:  # very old PTB without api_kwargs
            pass
    return InlineKeyboardButton(text, url=url)
