"""
Owner tools: /broadcast and /users.

/broadcast usage (owner only)
  1) /broadcast Your text here               -> text message to all users
  2) reply to ANY message with /broadcast    -> that message is sent as it is
     (text, photo, video, file/document, sticker, voice, audio, GIF ... formatting is kept)
  3) send a photo / video / file with the caption  "/broadcast Your caption"
Before sending, the bot shows a preview and asks  Yes ✅ / No ❌.
"""

import asyncio
import logging
import re
import secrets
from datetime import datetime, timezone

from telegram import Update, InlineKeyboardMarkup
from telegram.error import BadRequest, Forbidden, RetryAfter, TelegramError
from telegram.ext import ContextTypes

import texts
import userstore
from config import ADMIN_CHAT_ID
from database import get_db
from handlers.ui import btn

logger = logging.getLogger(__name__)

_SEND_DELAY = 0.05                   # ~20 messages / second (Telegram allows ~30)
_PROGRESS_EVERY = 100
_tasks: set = set()                  # keeps references to running broadcasts
CAPTION_CMD = re.compile(r"^/broadcast(?:@\w+)?(?:\s+|$)", re.IGNORECASE)


def _is_admin(update: Update) -> bool:
    return bool(update.effective_user) and update.effective_user.id == ADMIN_CHAT_ID


async def _deny(update: Update) -> None:
    if update.callback_query:
        await update.callback_query.answer("⛔ Unauthorized", show_alert=True)
    elif update.message:
        await update.message.reply_text(
            "⛔ <b>Unauthorized</b>\n\nThis action is restricted to the owner.", parse_mode="HTML")


def _now():
    return datetime.now(timezone.utc)


# ═════════════════════════════════════════════════════════════════════════════
# /users
# ═════════════════════════════════════════════════════════════════════════════

async def users_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_admin(update):
        await _deny(update)
        return
    s = await userstore.get_stats()
    await update.message.reply_text(
        "👥 <b>Bot Users</b>\n"
        "\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"👤 Total users: <b>{s['total']}</b>\n"
        f"✅ Active: <b>{s['active']}</b>\n"
        f"🚫 Blocked the bot: <b>{s['blocked']}</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🆕 Joined today: <b>{s['today']}</b>\n"
        f"📅 Last 7 days: <b>{s['week']}</b>\n"
        "\n"
        f"💾 Saved in MongoDB + <code>{userstore.USERS_JSON.name}</code>",
        parse_mode="HTML",
    )


# ═════════════════════════════════════════════════════════════════════════════
# /broadcast  (preview -> confirm -> send)
# ═════════════════════════════════════════════════════════════════════════════

async def broadcast_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/broadcast text   or   reply to any message with /broadcast"""
    if not _is_admin(update):
        await _deny(update)
        return
    msg = update.message
    reply = msg.reply_to_message
    parts = (msg.text or "").split(None, 1)
    raw = parts[1].strip() if len(parts) > 1 else ""

    if reply:
        await _prepare(update, context, kind="copy", from_chat_id=reply.chat_id,
                       message_id=reply.message_id, caption=None)
    elif raw:
        await _prepare(update, context, kind="text", text=raw)
    else:
        await msg.reply_text(
            "📢 <b>Broadcast — how to use</b>\n"
            "\n"
            "1️⃣ <code>/broadcast Your text here</code>\n"
            "2️⃣ <b>Reply</b> to any message (text, photo, video, file, sticker…) with <code>/broadcast</code>\n"
            "3️⃣ Send a photo / video / file with the caption <code>/broadcast Your caption</code>\n"
            "\nYou will see a preview and confirm before anything is sent.",
            parse_mode="HTML")


async def broadcast_caption_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Media sent by the owner with the caption '/broadcast ...'."""
    if not _is_admin(update):
        return
    msg = update.message
    caption = CAPTION_CMD.sub("", msg.caption or "", count=1).strip()
    await _prepare(update, context, kind="copy", from_chat_id=msg.chat_id,
                   message_id=msg.message_id, caption=caption)


async def _prepare(update: Update, context: ContextTypes.DEFAULT_TYPE, *, kind: str,
                   text: str = None, from_chat_id: int = None, message_id: int = None,
                   caption: str = None) -> None:
    msg = update.message
    ids = await userstore.active_ids()
    total = len([i for i in ids if i != ADMIN_CHAT_ID])
    if total == 0:
        await msg.reply_text("⚠️ There are no users to broadcast to yet.")
        return

    # preview (exactly what users will receive)
    try:
        if kind == "text":
            await context.bot.send_message(ADMIN_CHAT_ID, text)
        else:
            await context.bot.copy_message(ADMIN_CHAT_ID, from_chat_id, message_id, caption=caption)
    except TelegramError as exc:
        await msg.reply_text(f"⚠️ Could not prepare this message: {texts.esc(exc)}", parse_mode="HTML")
        return

    bid = secrets.token_hex(4)
    db = await get_db()
    await db.broadcasts.insert_one({
        "_id": bid, "kind": kind, "text": text, "from_chat_id": from_chat_id,
        "message_id": message_id, "caption": caption, "status": "pending",
        "total": total, "sent": 0, "failed": 0, "blocked": 0, "created_at": _now(),
    })
    await msg.reply_text(
        "📢 <b>Broadcast preview (above)</b>\n"
        f"👥 It will be sent to <b>{total}</b> user(s).\n\nSend it now?",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([[
            btn("Send ✅", f"bcy_{bid}", "success"), btn("Cancel ❌", f"bcn_{bid}", "danger"),
        ]]),
    )


async def broadcast_confirm_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`bcy_{id}` — Send ✅"""
    query = update.callback_query
    if not _is_admin(update):
        await _deny(update)
        return
    await query.answer()
    bid = query.data.split("_", 1)[1]
    db = await get_db()
    doc = await db.broadcasts.find_one_and_update(
        {"_id": bid, "status": "pending"}, {"$set": {"status": "sending", "started_at": _now()}})
    if not doc:
        await query.edit_message_text("ℹ️ This broadcast was already sent or cancelled.")
        return
    await query.edit_message_text("📤 <b>Broadcast started…</b>", parse_mode="HTML")
    task = asyncio.create_task(_run(context.bot, doc, query.message.chat_id, query.message.message_id))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def broadcast_cancel_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`bcn_{id}` — Cancel ❌"""
    query = update.callback_query
    if not _is_admin(update):
        await _deny(update)
        return
    await query.answer("Cancelled")
    db = await get_db()
    await db.broadcasts.update_one(
        {"_id": query.data.split("_", 1)[1], "status": "pending"}, {"$set": {"status": "cancelled"}})
    await query.edit_message_text("↩️ <b>Broadcast cancelled.</b> Nothing was sent.", parse_mode="HTML")


async def _send_one(bot, doc: dict, chat_id: int) -> None:
    if doc["kind"] == "text":
        await bot.send_message(chat_id, doc["text"])
    else:
        await bot.copy_message(chat_id, doc["from_chat_id"], doc["message_id"], caption=doc.get("caption"))


async def _run(bot, doc: dict, owner_chat: int, progress_msg_id: int) -> None:
    ids = [i for i in await userstore.active_ids() if i != ADMIN_CHAT_ID]
    sent = failed = blocked = 0
    db = await get_db()

    async def progress(final: bool = False) -> None:
        head = "✅ <b>Broadcast finished!</b>" if final else "📤 <b>Broadcasting…</b>"
        text = (f"{head}\n\n👥 Total: <b>{len(ids)}</b>\n✅ Delivered: <b>{sent}</b>\n"
                f"🚫 Blocked the bot: <b>{blocked}</b>\n⚠️ Failed: <b>{failed}</b>")
        try:
            await bot.edit_message_text(text, chat_id=owner_chat, message_id=progress_msg_id, parse_mode="HTML")
        except TelegramError:
            pass

    for n, uid in enumerate(ids, start=1):
        for attempt in (1, 2):
            try:
                await _send_one(bot, doc, uid)
                sent += 1
            except RetryAfter as exc:
                await asyncio.sleep(float(exc.retry_after) + 1)
                if attempt == 1:
                    continue                      # try once more after the flood wait
                failed += 1
            except Forbidden:
                blocked += 1
                await userstore.mark_blocked(uid)
            except BadRequest as exc:
                if "chat not found" in str(exc).lower():
                    blocked += 1
                    await userstore.mark_blocked(uid)
                else:
                    failed += 1
            except TelegramError as exc:
                logger.warning("broadcast to %s failed: %s", uid, exc)
                failed += 1
            break
        await asyncio.sleep(_SEND_DELAY)
        if n % _PROGRESS_EVERY == 0:
            await progress()

    await db.broadcasts.update_one(
        {"_id": doc["_id"]},
        {"$set": {"status": "done", "sent": sent, "failed": failed, "blocked": blocked, "finished_at": _now()}})
    await progress(final=True)
