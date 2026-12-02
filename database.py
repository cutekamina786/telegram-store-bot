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
from ids import gen_order_code, gen_product_code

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
    # Random 7-char order IDs / 5-char product IDs (partial index: old docs without a code are fine)
    await db.orders.create_index(
        [("order_code", ASCENDING)], unique=True,
        partialFilterExpression={"order_code": {"$type": "string"}},
    )
    await db.products.create_index(
        [("code", ASCENDING)], unique=True,
        partialFilterExpression={"code": {"$type": "string"}},
    )
    await db.orders.create_index([("utr", ASCENDING)])


async def _unique_code(coll, field: str, gen) -> str:
    """Generate a random code that is not used yet in `coll`."""
    while True:
        code = gen()
        if await coll.count_documents({field: code}, limit=1) == 0:
            return code


async def seed_data() -> None:
    """
    Insert the BGMI product catalog ONLY when the categories collection is
    empty (first run). The catalog is one flat list (no Android / iOS split).
    """
    db = await get_db()
    if await db.categories.count_documents({}, limit=1) > 0:
        return  # data already seeded

    now = datetime.now(timezone.utc)

    cat_id = await next_id("categories")
    await db.categories.insert_one({
        "id": cat_id, "name": "🎯 Product",
        "description": "Product Details",
        "emoji": "🎯", "is_active": True, "created_at": now,
    })

    # ─────────────────────────────────────────────────────────────────────
    #  EDIT HERE: product names (1st line = Product 1, 2nd line = Product 2 ...)
    #  Replace each "Product-NN Here" with your real name. Keep the quotes and the comma.
    #  The number of lines = the number of products (add/remove lines as you like).
    # ─────────────────────────────────────────────────────────────────────
    DEFAULT_PRICE = 399.0

    PRODUCT_NAMES = [
        "Mix New channel price 99",        # 1
        "Dad Daught£r❤️‍🔥",        # 2
        "Fu'ckïng C £ P k!d ❤️‍🔥",        # 3
        "R@pe Force ❤️‍🔥",        # 4
        "Und@erAge Teen ❤️‍🔥",        # 5
        "Real Teen k!d ❤️‍🔥",        # 6
        "Brother Sister New ❤️‍🔥",        # 7
        "Desi x Punjabi Leak❤️‍🔥",        # 8
        "Vip C £ P k!d ❤️‍🔥",        # 9
        "Indian New k!d C £ P❤️‍🔥",        # 10
        "Indian Desi special ❤️‍🔥",        # 11
        "Indian Leaks ❤️‍🔥",        # 12
        "Indian Special Vip❤️‍🔥",        # 13
        "Sis bro k!d New ❤️‍🔥",        # 14
        "Sister brother 2 ❤️‍🔥",        # 15
        "Hard£C0re C £ l❤️‍🔥",        # 16
        "Brazil/latino ( black )❤️‍🔥",        # 17
        "Brazil/latino 2❤️‍🔥",        # 18
        "Long deturation C £ P❤️‍🔥",        # 19
        "Full C £ P k!d series ❤️‍🔥",        # 20
        "School teen (1)❤️‍🔥",        # 21
        "School Leaks (2)❤️‍🔥",        # 22
        "School College (3)❤️‍🔥",        # 23
        "School Girls (4)❤️‍🔥",        # 24
        "Sleeping T££ns❤️‍🔥",        # 25
        "Vintage C £ P ❤️‍🔥",        # 26
        "Zoo Animal C £ P❤️‍🔥",        # 27
        "Animal with girl.❤️‍🔥",        # 28
        "IP/cam Spy❤️‍🔥",        # 29
        "Hidden spy ❤️‍🔥",        # 30
        "Gay boy  C £ P  ❤️‍🔥",        # 31
        "Mom S@n ❤️‍🔥",        # 32
        "Girl Feet 🐾 ❤️‍🔥",        # 33
        "Femdom ❤️‍🔥",        # 34
        "Pee/scat❤️‍🔥",        # 35
        "pee/scat (2)❤️‍🔥",        # 36
        "Cubby Fat  T££n❤️‍🔥",        # 37
        "Punjabi VIP❤️‍🔥",        # 38
        "Mallu Tamil ❤️‍🔥",        # 39
        "Extra Small❤️‍🔥",        # 40
        "Solo girl USA ❤️‍🔥",        # 41
        "Lesb@ian ❤️‍🔥",        # 42
        "Lesbian 2❤️‍🔥",        # 43
        "Pee voyuer❤️‍🔥",        # 44
        "25,000 Special C £ p❤️‍🔥",        # 45
        "SNAP & INSTA ❤️‍🔥",        # 46
        "IP/Cam Spy (2)❤️‍🔥",        # 47
        "𝐈𝐧𝐝𝐢𝐚𝐧 𝐈𝐏-𝐂𝐚𝐦/𝐒𝐩𝐲❤️‍🔥",        # 48
        "Real R@pes And Drugged ❤️‍🔥",        # 49
        "𝐊𝐨𝐫𝐞𝐚𝐧 𝐓𝐞𝐞𝐧𝐬❤️‍🔥",        # 50
        "𝐓𝐚𝐦𝐢𝐥 𝐂𝐏/𝐓𝐞𝐞𝐧❤️‍🔥 ",        # 51
        "𝐓𝐚𝐧𝐠𝐨 𝐈𝐧𝐝𝐢𝐚𝐧❤️‍🔥",        # 52
        "𝐀𝐬𝐢𝐚𝐧 𝐎𝐧𝐥𝐲 𝐅𝐚𝐧𝐬❤️‍🔥 ",        # 53
        "𝐒𝐧𝐚𝐩/𝐈𝐧𝐬𝐭𝐚 𝐋𝐞𝐚𝐤𝐬 2❤️‍🔥",        # 54
        "𝐂𝐚𝐧𝐝𝐢𝐝 𝐕𝐢𝐝𝐞𝐨𝐬❤️‍🔥",        # 55
        "𝐀𝐬𝐢𝐚𝐧 𝐓𝐞𝐞𝐧𝐬",        # 56
        "𝐁𝐃𝐌𝐒 𝐒𝐩𝐞𝐜𝐢𝐚𝐥£❤️‍🔥",        # 57
        "𝐁𝐫𝐞𝐚𝐬𝐭𝐅𝐞𝐞𝐝𝐢𝐧𝐠❤️‍🔥",        # 58
        "𝐎𝐦𝐞𝐠𝐥𝐞 𝐒𝐩𝐞𝐜𝐢𝐚𝐥❤️‍🔥",        # 59
        "Oral Bl0wj0b ❤️‍🔥",        # 60
        "𝐈𝐧𝐝 𝐃𝐢𝐜𝐤 𝐅𝐥𝐚𝐬𝐡❤️‍🔥",        # 61
        "𝐃𝐢𝐜𝐤 𝐅𝐥𝐚𝐬𝐡❤️‍🔥",        # 62
        "𝐀𝐧𝐢𝐦𝐞/𝐀𝐢❤️‍🔥",        # 63
        "indian virel MMS 10k❤️‍🔥",        # 64
    ]

    # Products whose price is different: {product number: price}
    PRICE_OVERRIDES = {
         1: 99.0,
        # 10: 499.0,
    }

    catalog = [
        (name.strip(), f"{name.strip()} Details Here", PRICE_OVERRIDES.get(i, DEFAULT_PRICE))
        for i, name in enumerate(PRODUCT_NAMES, start=1)
        if name and name.strip()
    ]
    if not catalog:
        return

    first_id = await next_id("products", len(catalog))
    docs = []
    used_codes = set()
    for offset, (name, description, price) in enumerate(catalog):
        code = gen_product_code()
        while code in used_codes:
            code = gen_product_code()
        used_codes.add(code)
        docs.append({
            "id": first_id + offset,
            "code": code,
            "position": first_id + offset,
            "category_id": cat_id,
            "name": name,
            "description": description,
            "price": price,
            "currency": "INR",
            "is_active": True,
            "created_at": now,
        })
    await db.products.insert_many(docs)


async def migrate_data() -> None:
    """
    One-time / idempotent upgrades for databases created by the OLD bot version:
      1. give every product a random `code` and a `position`
      2. give every order a random 7-char `order_code`
      3. merge the old Android / iOS duplicate catalog into one flat list
    """
    db = await get_db()

    # 1) product codes + positions
    products = await db.products.find(
        {"$or": [{"code": {"$exists": False}}, {"position": {"$exists": False}}]},
        {"_id": 0, "id": 1, "code": 1, "position": 1},
    ).to_list(length=None)
    for p in products:
        upd = {}
        if not p.get("code"):
            upd["code"] = await _unique_code(db.products, "code", gen_product_code)
        if p.get("position") is None:
            upd["position"] = p["id"]
        if upd:
            await db.products.update_one({"id": p["id"]}, {"$set": upd})

    # 2) order codes
    orders = await db.orders.find(
        {"order_code": {"$exists": False}}, {"_id": 0, "id": 1}
    ).to_list(length=None)
    for o in orders:
        code = await _unique_code(db.orders, "order_code", gen_order_code)
        await db.orders.update_one({"id": o["id"]}, {"$set": {"order_code": code}})

    # 3) flat catalog (hide iOS duplicates that have no stock and no orders)
    if await db.settings.find_one({"_id": "flat_catalog_migrated"}):
        return
    cats = await db.categories.find({}, {"_id": 0}).to_list(length=None)
    android_ids = [c["id"] for c in cats if "android" in c["name"].lower()]
    ios_ids = [c["id"] for c in cats if "ios" in c["name"].lower()]
    if android_ids and ios_ids:
        android_products = await db.products.find(
            {"category_id": {"$in": android_ids}}, {"_id": 0, "name": 1}
        ).to_list(length=None)
        android_names = {p["name"] for p in android_products}
        ios_products = await db.products.find(
            {"category_id": {"$in": ios_ids}, "is_active": True}, {"_id": 0}
        ).to_list(length=None)
        for p in ios_products:
            if p["name"] not in android_names:
                continue
            keys = await db.digital_keys.count_documents(
                {"product_id": p["id"], "is_sold": False}, limit=1
            )
            used = await db.orders.count_documents({"product_id": p["id"]}, limit=1)
            if keys == 0 and used == 0:
                await db.products.update_one(
                    {"id": p["id"]},
                    {"$set": {"is_active": False, "hidden_reason": "ios_duplicate"}},
                )
            elif not p["name"].endswith("(iOS)"):
                # has stock/orders: keep it, but make the name different from the Android one
                await db.products.update_one(
                    {"id": p["id"]}, {"$set": {"name": p["name"] + " (iOS)"}}
                )
    await db.settings.update_one(
        {"_id": "flat_catalog_migrated"}, {"$set": {"value": True}}, upsert=True
    )
