"""
Async MongoDB database manager for the Telegram Digital Store Bot.

Uses PyMongo's native async client (AsyncMongoClient) for MongoDB Atlas.

Collections (same names as the old tables):
    categories, products, digital_keys, orders

Every document keeps an integer ``id`` field (auto-incremented through the
``counters`` collection) so the rest of the bot — callback data like
``prod_5`` / ``approve_12`` and order numbers like ``#12`` — works exactly
as before.
"""

from datetime import datetime, timezone
from typing import List

from pymongo import AsyncMongoClient, ASCENDING, ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase

from config import MONGODB_URI, MONGODB_DB

# Global client / database handles (created lazily inside the running event loop)
_client: AsyncMongoClient | None = None
_db: AsyncDatabase | None = None


async def get_db() -> AsyncDatabase:
    """Get or create the MongoDB database handle."""
    global _client, _db
    if _db is None:
        _client = AsyncMongoClient(MONGODB_URI, serverSelectionTimeoutMS=15000)
        try:
            _db = _client.get_default_database()  # db name given inside the URI
        except Exception:
            _db = _client[MONGODB_DB]
    return _db


async def next_id(name: str, count: int = 1) -> int:
    """
    Atomically reserve ``count`` sequential ids for collection ``name``.

    Returns the FIRST reserved id (ids are first .. first + count - 1).
    """
    db = await get_db()
    doc = await db.counters.find_one_and_update(
        {"_id": name},
        {"$inc": {"seq": count}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return doc["seq"] - count + 1


async def init_db() -> None:
    """Create all indexes if they do not already exist (collections are lazy in MongoDB)."""
    db = await get_db()
    await db.command("ping")  # fail fast if the connection / credentials are wrong

    await db.categories.create_index([("id", ASCENDING)], unique=True)
    await db.products.create_index([("id", ASCENDING)], unique=True)
    await db.products.create_index([("category_id", ASCENDING)])
    await db.digital_keys.create_index([("id", ASCENDING)], unique=True)
    await db.digital_keys.create_index(
        [("product_id", ASCENDING), ("is_sold", ASCENDING), ("id", ASCENDING)]
    )
    await db.orders.create_index([("id", ASCENDING)], unique=True)
    await db.orders.create_index([("user_id", ASCENDING)])
    await db.orders.create_index([("status", ASCENDING)])


async def seed_data() -> None:
    """
    Insert BGMI product catalog (Android + iOS) ONLY when the categories
    collection is empty (first run).
    """
    db = await get_db()
    if await db.categories.count_documents({}, limit=1) > 0:
        return  # data already seeded

    now = datetime.now(timezone.utc)

    # --- Categories (one per platform) ---
    android_id = await next_id("categories", 2)
    ios_id = android_id + 1
    await db.categories.insert_many([
        {
            "id": android_id, "name": "📱 BGMI Android",
            "description": "BGMI mod keys for Android devices",
            "emoji": "📱", "is_active": True, "created_at": now,
        },
        {
            "id": ios_id, "name": "🍎 BGMI iOS",
            "description": "BGMI mod keys for iOS devices",
            "emoji": "🍎", "is_active": True, "created_at": now,
        },
    ])

    # --- Products ---
    # Same catalog for both platforms: (name, description, price)
    catalog = [
        ("MARS Loader — 1 Day",   "Cheap ESP + Aimbot • Anti-cheat bypass • Auto-update on patch • Full ESP suite • 1 Day access",    80.0),
        ("MARS Loader — 3 Day",   "Cheap ESP + Aimbot • Anti-cheat bypass • Auto-update on patch • Full ESP suite • 3 Day access",   200.0),
        ("MARS Loader — 1 Week",  "Cheap ESP + Aimbot • Anti-cheat bypass • Auto-update on patch • Full ESP suite • 1 Week access",  320.0),
        ("MARS Loader — 1 Month", "Cheap ESP + Aimbot • Anti-cheat bypass • Auto-update on patch • Full ESP suite • 1 Month access", 650.0),
        ("ZTRAX — 1 Day",    "Bypass with ESP + Aimbot • Touch simulation aimbot • Recoil control • Bullet prediction • 1 Day access",      140.0),
        ("ZTRAX — 1 Week",   "Bypass with ESP + Aimbot • Touch simulation aimbot • Recoil control • Bullet prediction • 1 Week access",     400.0),
        ("ZTRAX — 1 Month",  "Bypass with ESP + Aimbot • Touch simulation aimbot • Recoil control • Bullet prediction • 1 Month access",    999.0),
        ("ZTRAX — Season",   "Bypass with ESP + Aimbot • Touch simulation aimbot • Recoil control • Bullet prediction • Full Season access", 1400.0),
        ("King Mod — 1 Day",   "Premium Skins + Kill Message + ESP + Aimbot • Custom kill messages • Premium weapon skins • 360° ESP • 1 Day access",   200.0),
        ("King Mod — 1 Week",  "Premium Skins + Kill Message + ESP + Aimbot • Custom kill messages • Premium weapon skins • 360° ESP • 1 Week access",  700.0),
        ("King Mod — 1 Month", "Premium Skins + Kill Message + ESP + Aimbot • Custom kill messages • Premium weapon skins • 360° ESP • 1 Month access", 1800.0),
    ]

    # Android products first (in order), then iOS products (in order)
    rows: List[tuple] = [(android_id, *item) for item in catalog] + \
                        [(ios_id, *item) for item in catalog]

    first_id = await next_id("products", len(rows))
    docs = []
    for offset, (category_id, name, description, price) in enumerate(rows):
        docs.append({
            "id": first_id + offset,
            "category_id": category_id,
            "name": name,
            "description": description,
            "price": price,
            "currency": "INR",
            "is_active": True,
            "created_at": now,
        })
    await db.products.insert_many(docs)
