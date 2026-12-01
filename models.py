"""
Async query / mutation functions for the Telegram Digital Store Bot.

Uses MongoDB (PyMongo async client). Function names, arguments and returned
dict shapes are identical to the old PostgreSQL version, so the handlers
need no changes.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pymongo import ASCENDING, DESCENDING

from database import get_db, next_id

# Never return Mongo's internal _id — the bot uses its own integer `id`.
_NO_OID = {"_id": 0}


# ── Helpers ──────────────────────────────────────────────────────────────────

def _key_doc(doc: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Add a `value` alias for `key_value` (admin.py reads key_record["value"])."""
    if doc is None:
        return None
    doc["value"] = doc.get("key_value")
    return doc


async def _with_product_names(orders: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Attach `product_name` to each order (replaces the old SQL LEFT JOIN)."""
    if not orders:
        return orders
    db = await get_db()
    ids = list({o["product_id"] for o in orders if o.get("product_id") is not None})
    names: Dict[int, str] = {}
    if ids:
        async for p in db.products.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "name": 1}):
            names[p["id"]] = p["name"]
    for o in orders:
        o["product_name"] = names.get(o.get("product_id"))
    return orders


# ---------------------------------------------------------------------------
# Categories
# ---------------------------------------------------------------------------

async def get_categories() -> List[Dict[str, Any]]:
    """Return all active categories."""
    db = await get_db()
    cursor = db.categories.find({"is_active": True}, _NO_OID).sort("id", ASCENDING)
    return await cursor.to_list(length=None)


async def get_category(category_id: int) -> Optional[Dict[str, Any]]:
    """Return a single category by id, or None."""
    db = await get_db()
    return await db.categories.find_one({"id": category_id}, _NO_OID)


# ---------------------------------------------------------------------------
# Products
# ---------------------------------------------------------------------------

async def get_products_by_category(category_id: int) -> List[Dict[str, Any]]:
    """Return all active products in a category."""
    db = await get_db()
    cursor = db.products.find(
        {"category_id": category_id, "is_active": True}, _NO_OID
    ).sort("id", ASCENDING)
    return await cursor.to_list(length=None)


async def get_product(product_id: int) -> Optional[Dict[str, Any]]:
    """Return a single product by id, or None."""
    db = await get_db()
    return await db.products.find_one({"id": product_id}, _NO_OID)


# ---------------------------------------------------------------------------
# Digital Keys / Stock
# ---------------------------------------------------------------------------

async def get_stock_count(product_id: int) -> int:
    """Return the number of unsold keys available for a product."""
    db = await get_db()
    count = await db.digital_keys.count_documents(
        {"product_id": product_id, "is_sold": False}
    )
    return count or 0


async def get_available_key(product_id: int) -> Optional[Dict[str, Any]]:
    """Return the first unsold key for a product, or None."""
    db = await get_db()
    doc = await db.digital_keys.find_one(
        {"product_id": product_id, "is_sold": False},
        _NO_OID,
        sort=[("id", ASCENDING)],
    )
    return _key_doc(doc)


async def mark_key_sold(key_id: int, order_id: int) -> None:
    """Mark a digital key as sold and record the timestamp."""
    db = await get_db()
    now = datetime.now(timezone.utc)
    await db.digital_keys.update_one(
        {"id": key_id},
        {"$set": {"is_sold": True, "order_id": order_id, "sold_at": now}},
    )


async def add_digital_keys(product_id: int, keys_list: List[str]) -> int:
    """Bulk-insert digital keys for a product. Return the count added."""
    clean_keys = [k.strip() for k in keys_list if k.strip()]
    if not clean_keys:
        return 0

    db = await get_db()
    now = datetime.now(timezone.utc)
    first_id = await next_id("digital_keys", len(clean_keys))
    docs = [
        {
            "id": first_id + i,
            "product_id": product_id,
            "key_value": key,
            "is_sold": False,
            "order_id": None,
            "added_at": now,
            "sold_at": None,
        }
        for i, key in enumerate(clean_keys)
    ]
    await db.digital_keys.insert_many(docs)
    return len(clean_keys)


# ---------------------------------------------------------------------------
# Orders
# ---------------------------------------------------------------------------

async def create_order(
    user_id: int,
    username: Optional[str],
    first_name: Optional[str],
    product_id: int,
    quantity: int,
    total_price: float,
    payment_proof_file_id: Optional[str],
) -> int:
    """Create a new order and return its id."""
    db = await get_db()
    order_id = await next_id("orders")
    now = datetime.now(timezone.utc)
    await db.orders.insert_one({
        "id": order_id,
        "user_id": user_id,
        "username": username,
        "first_name": first_name,
        "product_id": product_id,
        "quantity": quantity,
        "total_price": total_price,
        "status": "PENDING",
        "payment_proof_file_id": payment_proof_file_id,
        "delivered_key": None,
        "created_at": now,
        "updated_at": now,
    })
    return order_id


async def get_order(order_id: int) -> Optional[Dict[str, Any]]:
    """Return a single order with the product name joined in."""
    db = await get_db()
    order = await db.orders.find_one({"id": order_id}, _NO_OID)
    if not order:
        return None
    return (await _with_product_names([order]))[0]


async def get_user_orders(user_id: int) -> List[Dict[str, Any]]:
    """Return all orders for a user with product names, newest first."""
    db = await get_db()
    cursor = db.orders.find({"user_id": user_id}, _NO_OID).sort(
        [("created_at", DESCENDING), ("id", DESCENDING)]
    )
    orders = await cursor.to_list(length=None)
    return await _with_product_names(orders)


async def update_order_status(order_id: int, status: str) -> None:
    """Update the status of an order and refresh updated_at."""
    db = await get_db()
    now = datetime.now(timezone.utc)
    await db.orders.update_one(
        {"id": order_id},
        {"$set": {"status": status, "updated_at": now}},
    )


async def set_order_delivered_key(order_id: int, key_value: str) -> None:
    """Record the delivered key on the order."""
    db = await get_db()
    now = datetime.now(timezone.utc)
    await db.orders.update_one(
        {"id": order_id},
        {"$set": {"delivered_key": key_value, "updated_at": now}},
    )


async def get_pending_orders() -> List[Dict[str, Any]]:
    """Return all orders with PENDING status, with product names."""
    db = await get_db()
    cursor = db.orders.find({"status": "PENDING"}, _NO_OID).sort(
        [("created_at", ASCENDING), ("id", ASCENDING)]
    )
    orders = await cursor.to_list(length=None)
    return await _with_product_names(orders)


async def get_order_stats() -> Dict[str, Any]:
    """
    Return aggregate order statistics:
    total_orders, pending_count, approved_count, delivered_count, total_revenue.
    """
    db = await get_db()
    total_orders = await db.orders.count_documents({})
    pending_count = await db.orders.count_documents({"status": "PENDING"})
    approved_count = await db.orders.count_documents({"status": "APPROVED"})
    delivered_count = await db.orders.count_documents({"status": "DELIVERED"})

    cursor = await db.orders.aggregate([
        {"$match": {"status": "DELIVERED"}},
        {"$group": {"_id": None, "total": {"$sum": "$total_price"}}},
    ])
    result = await cursor.to_list(length=1)
    total_revenue = result[0]["total"] if result else 0

    return {
        "total_orders": total_orders,
        "pending_count": pending_count,
        "approved_count": approved_count,
        "delivered_count": delivered_count,
        "total_revenue": float(total_revenue or 0),
    }


# ---------------------------------------------------------------------------
# Admin helpers – add new products / categories
# ---------------------------------------------------------------------------

async def add_product(
    category_id: int,
    name: str,
    description: str,
    price: float,
) -> int:
    """Insert a new product and return its id."""
    db = await get_db()
    product_id = await next_id("products")
    await db.products.insert_one({
        "id": product_id,
        "category_id": category_id,
        "name": name,
        "description": description,
        "price": price,
        "currency": "INR",
        "is_active": True,
        "created_at": datetime.now(timezone.utc),
    })
    return product_id


async def add_category(name: str, description: str, emoji: str) -> int:
    """Insert a new category and return its id."""
    db = await get_db()
    category_id = await next_id("categories")
    await db.categories.insert_one({
        "id": category_id,
        "name": name,
        "description": description,
        "emoji": emoji,
        "is_active": True,
        "created_at": datetime.now(timezone.utc),
    })
    return category_id
