"""
User registry.

Every person who talks to the bot is saved in MongoDB (collection `users`) AND
mirrored to a JSON file (users_backup.json). On every start the bot merges the
JSON file back into MongoDB, so the user list survives restarts / re-deploys
even if one of the two storages is lost.

MongoDB is the main storage (used for broadcasts and /users).
"""

import asyncio
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

from database import get_db

logger = logging.getLogger(__name__)

USERS_JSON = Path(os.environ.get("USERS_JSON_PATH", Path(__file__).resolve().parent / "users_backup.json"))
_EXPORT_DELAY = 10          # seconds - many new users within this time = ONE file write
_IST = timezone(timedelta(hours=5, minutes=30))

_known: set = set()         # user ids already saved in this run (avoids a DB write per message)
_export_task = None


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ── JSON mirror ──────────────────────────────────────────────────────────────

def _to_json_value(v: Any) -> Any:
    return v.isoformat() if isinstance(v, datetime) else v


def _from_json_doc(d: Dict[str, Any]) -> Dict[str, Any]:
    doc = dict(d)
    for k in ("joined_at", "last_seen"):
        if isinstance(doc.get(k), str):
            try:
                doc[k] = datetime.fromisoformat(doc[k])
            except ValueError:
                doc[k] = _now()
    return doc


def _write_file(payload: Dict[str, Any]) -> None:
    USERS_JSON.parent.mkdir(parents=True, exist_ok=True)
    tmp = USERS_JSON.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, USERS_JSON)          # atomic - a crash can never leave a half-written file


async def export_json() -> int:
    """Write all users from MongoDB to users_backup.json. Returns the user count."""
    db = await get_db()
    docs = await db.users.find({}).to_list(length=None)
    users = [{k: _to_json_value(v) for k, v in d.items()} for d in docs]
    payload = {"exported_at": _now().isoformat(), "count": len(users), "users": users}
    try:
        await asyncio.to_thread(_write_file, payload)
    except OSError as exc:
        logger.warning("Could not write %s: %s", USERS_JSON, exc)
    return len(users)


async def _delayed_export() -> None:
    global _export_task
    try:
        await asyncio.sleep(_EXPORT_DELAY)
        await export_json()
    finally:
        _export_task = None


def _schedule_export() -> None:
    global _export_task
    if _export_task is None:
        _export_task = asyncio.create_task(_delayed_export())


async def import_json() -> int:
    """Merge users_backup.json into MongoDB (only users that are missing). Returns how many were added."""
    if not USERS_JSON.exists():
        return 0
    try:
        data = json.loads(USERS_JSON.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("Could not read %s: %s", USERS_JSON, exc)
        return 0
    db = await get_db()
    added = 0
    for raw in data.get("users", []):
        doc = _from_json_doc(raw)
        uid = doc.pop("_id", None)
        if uid is None:
            continue
        res = await db.users.update_one({"_id": uid}, {"$setOnInsert": doc}, upsert=True)
        if res.upserted_id is not None:
            added += 1
    return added


# ── Startup / shutdown ───────────────────────────────────────────────────────

async def init() -> None:
    db = await get_db()
    await db.users.create_index("joined_at")
    added = await import_json()
    ids = await db.users.find({}, {"_id": 1}).to_list(length=None)
    _known.clear()
    _known.update(d["_id"] for d in ids)
    total = await export_json()
    logger.info("Users: %d in database (%d restored from %s)", total, added, USERS_JSON.name)


async def shutdown() -> None:
    try:
        await export_json()
    except Exception as exc:  # never block shutdown
        logger.warning("Final user export failed: %s", exc)


# ── Tracking ─────────────────────────────────────────────────────────────────

async def track(user) -> bool:
    """Save a user the first time we see him in this run. Returns True if he is brand new."""
    if user is None or getattr(user, "is_bot", False) or user.id in _known:
        return False
    db = await get_db()
    now = _now()
    res = await db.users.update_one(
        {"_id": user.id},
        {
            "$setOnInsert": {"joined_at": now},
            "$set": {
                "first_name": user.first_name, "last_name": user.last_name,
                "username": user.username, "language_code": getattr(user, "language_code", None),
                "last_seen": now, "blocked": False,
            },
        },
        upsert=True,
    )
    _known.add(user.id)
    is_new = res.upserted_id is not None
    if is_new:
        _schedule_export()
    return is_new


async def mark_blocked(user_id: int) -> None:
    """The user blocked the bot (seen while broadcasting)."""
    db = await get_db()
    await db.users.update_one({"_id": user_id}, {"$set": {"blocked": True}})
    _known.discard(user_id)       # if he comes back, track() re-activates him


async def claim_keyboard(user_id: int) -> bool:
    """True only the FIRST time (the bottom menu keyboard is sent once per user)."""
    db = await get_db()
    res = await db.users.update_one(
        {"_id": user_id, "kb_sent": {"$ne": True}}, {"$set": {"kb_sent": True}}
    )
    changed = getattr(res, "modified_count", 0)
    if changed:
        _schedule_export()
    return bool(changed)


# ── Queries ──────────────────────────────────────────────────────────────────

async def active_ids() -> List[int]:
    db = await get_db()
    docs = await db.users.find({"blocked": {"$ne": True}}, {"_id": 1}).to_list(length=None)
    return [d["_id"] for d in docs]


async def get_stats() -> Dict[str, Any]:
    db = await get_db()
    total = await db.users.count_documents({})
    blocked = await db.users.count_documents({"blocked": True})
    ist_midnight = datetime.now(_IST).replace(hour=0, minute=0, second=0, microsecond=0)
    today = await db.users.count_documents({"joined_at": {"$gte": ist_midnight.astimezone(timezone.utc)}})
    week = await db.users.count_documents({"joined_at": {"$gte": _now() - timedelta(days=7)}})
    return {"total": total, "blocked": blocked, "active": total - blocked, "today": today, "week": week}
