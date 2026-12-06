"""
Coupon system (owner creates coupons, customers apply them before paying).

Owner commands (see handlers/coupon.py):
    /NCoupon 30% | 3day | 0                 -> 30 % off, valid 3 days, ALL products
    /NCoupon ₹30 | 1day | K7M2Q             -> flat ₹30 off, 1 product
    /NCoupon 30% | 3day | K7M2Q, P4X9B      -> several products (comma separated)
    /NCoupon 30% | 3day | 0 | 50            -> (optional 4th value) max 50 users
    /status COUPON_ID    /remove COUPON_ID

Rules
-----
* The Coupon ID is random (8 chars, letters + digits) and it is ALSO the code the
  customer types.
* One customer can use ONE coupon only ONE time (on one product). A different
  coupon can still be used by the same customer.
* A coupon counts as "used" once the order reaches PENDING / APPROVED / DELIVERED.
  Cancelled / rejected / unfinished orders do NOT burn the coupon.

Stored in the `coupons` collection. The order keeps a `coupon` snapshot, so usage is
always read from the orders themselves (nothing in the old order flow had to change).
"""

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from pymongo import ASCENDING, DESCENDING

from database import get_db
from ids import _gen   # same random generator as order / product IDs

_NO_OID = {"_id": 0}

COUPON_CODE_LEN = 8
ACTIVE, DELETED = "ACTIVE", "DELETED"

# order statuses that really consume a coupon for a customer
USED_STATUSES = ("PENDING", "APPROVED", "DELIVERED")
# customer is still paying (counted as "in checkout", and against the max-users limit)
INCHECKOUT_STATUSES = ("AWAIT_UTR", "AWAIT_SS")

_indexes_ready = False


def _now() -> datetime:
    return datetime.now(timezone.utc)


def aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


# ═════════════════════════════════════════════════════════════════════════════
# Parsing  (pure functions)
# ═════════════════════════════════════════════════════════════════════════════

_DISCOUNT_PCT = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*%\s*$")
_DISCOUNT_INR = re.compile(r"^\s*(?:₹|rs\.?|inr)\s*(\d+(?:\.\d+)?)\s*(?:/-)?\s*$|^\s*(\d+(?:\.\d+)?)\s*(?:₹|rs\.?|inr)\s*(?:/-)?\s*$",
                           re.I)
_DURATION = re.compile(r"^\s*(\d+)\s*([a-z]*)\s*$", re.I)

_UNITS = {
    "": "d", "d": "d", "day": "d", "days": "d",
    "h": "h", "hr": "h", "hrs": "h", "hour": "h", "hours": "h",
    "m": "m", "min": "m", "mins": "m", "minute": "m", "minutes": "m",
    "w": "w", "week": "w", "weeks": "w",
}


def parse_discount(text: str) -> Tuple[Optional[str], Optional[float], str]:
    """'30%' -> ('percent', 30.0, '') | '₹30' -> ('flat', 30.0, '') | error -> (None, None, msg)"""
    m = _DISCOUNT_PCT.match(text or "")
    if m:
        value = float(m.group(1))
        if not 0 < value <= 99:
            return None, None, "Percent discount must be between 1% and 99%."
        return "percent", value, ""
    m = _DISCOUNT_INR.match(text or "")
    if m:
        value = float(m.group(1) or m.group(2))
        if value <= 0 or value > 1_000_000:
            return None, None, "Flat discount must be more than ₹0."
        return "flat", value, ""
    return None, None, "Discount must be like 30% (percent) or ₹30 (rupees)."


def parse_duration(text: str) -> Tuple[Optional[timedelta], str]:
    """'3day' / '3 days' / '12h' / '30m' / '2w' / '3' (= 3 days)."""
    m = _DURATION.match(text or "")
    if not m:
        return None, "Validity must be like 1day, 3day, 12h or 30m."
    n, unit = int(m.group(1)), _UNITS.get(m.group(2).lower())
    if unit is None or n <= 0:
        return None, "Validity must be like 1day, 3day, 12h or 30m."
    delta = {"d": timedelta(days=n), "h": timedelta(hours=n),
             "m": timedelta(minutes=n), "w": timedelta(weeks=n)}[unit]
    if delta > timedelta(days=3650):
        return None, "Validity is too long."
    return delta, ""


def split_refs(text: str) -> List[str]:
    """'a, b,c,' -> ['a','b','c']  (trailing comma / spaces are fine)"""
    return [p.strip() for p in re.split(r"[,\s]+", text or "") if p.strip()]


def fmt_discount(coupon: Dict[str, Any]) -> str:
    v = float(coupon["value"])
    s = str(int(v)) if v == int(v) else f"{v:.2f}"
    return f"{s}%" if coupon["kind"] == "percent" else f"₹{s}"


def _r2(x: float) -> float:
    return round(float(x) + 1e-9, 2)


def apply_discount(coupon: Dict[str, Any], price: float) -> Tuple[float, float]:
    """
    Returns (final_price, discount_amount).
    % coupon: price reduced by that percent. ₹ coupon: that many rupees are subtracted.
    The customer always pays at least ₹1 (a UPI payment can't be ₹0).
    """
    price = float(price)
    if coupon["kind"] == "percent":
        discount = _r2(price * float(coupon["value"]) / 100.0)
    else:
        discount = _r2(float(coupon["value"]))
    final = _r2(price - discount)
    if final < 1.0:
        final = 1.0 if price >= 1.0 else price
        discount = _r2(price - final)
    return final, max(discount, 0.0)


# ═════════════════════════════════════════════════════════════════════════════
# Database
# ═════════════════════════════════════════════════════════════════════════════

async def _ensure_indexes() -> None:
    global _indexes_ready
    if _indexes_ready:
        return
    db = await get_db()
    await db.coupons.create_index([("code", ASCENDING)], unique=True)
    await db.orders.create_index([("coupon.code", ASCENDING), ("user_id", ASCENDING)],
                                 sparse=True)
    _indexes_ready = True


async def create_coupon(kind: str, value: float, expires_at: datetime,
                        product_ids: List[int], max_users: int = 0,
                        created_by: Optional[int] = None) -> Dict[str, Any]:
    """product_ids == [] means ALL products."""
    from pymongo.errors import DuplicateKeyError
    await _ensure_indexes()
    db = await get_db()
    while True:
        doc = {
            "code": _gen(COUPON_CODE_LEN), "kind": kind, "value": float(value),
            "product_ids": list(product_ids), "all_products": not product_ids,
            "max_users": int(max_users or 0), "status": ACTIVE,
            "created_at": _now(), "expires_at": expires_at, "created_by": created_by,
        }
        try:
            await db.coupons.insert_one(doc)
            break
        except DuplicateKeyError:
            continue
    doc.pop("_id", None)
    return doc


async def get_coupon(code: str) -> Optional[Dict[str, Any]]:
    code = re.sub(r"\s+", "", code or "").upper()
    if not code:
        return None
    db = await get_db()
    return await db.coupons.find_one({"code": code}, _NO_OID)


async def list_coupons(limit: int = 30) -> List[Dict[str, Any]]:
    db = await get_db()
    cur = db.coupons.find({}, _NO_OID).sort("created_at", DESCENDING).limit(limit)
    return await cur.to_list(length=None)


async def delete_coupon(code: str) -> bool:
    """Soft delete: nobody can use it any more; old orders that used it stay untouched."""
    db = await get_db()
    res = await db.coupons.update_one(
        {"code": code, "status": ACTIVE},
        {"$set": {"status": DELETED, "deleted_at": _now()}},
    )
    return res.modified_count > 0


async def user_has_used(code: str, user_id: int) -> bool:
    db = await get_db()
    return await db.orders.count_documents(
        {"coupon.code": code, "user_id": user_id, "status": {"$in": list(USED_STATUSES)}},
        limit=1,
    ) > 0


async def usage_counts(code: str, exclude_user: Optional[int] = None) -> Tuple[int, int]:
    """(users who used it, users currently paying with it) — distinct users."""
    db = await get_db()

    async def _distinct(statuses) -> int:
        flt: Dict[str, Any] = {"coupon.code": code, "status": {"$in": list(statuses)}}
        users = await db.orders.distinct("user_id", flt)
        return len([u for u in users if u != exclude_user])

    return await _distinct(USED_STATUSES), await _distinct(INCHECKOUT_STATUSES)


async def coupon_orders(code: str, limit: int = 15) -> List[Dict[str, Any]]:
    """Orders that used the coupon (newest first) — for /status."""
    db = await get_db()
    cur = db.orders.find(
        {"coupon.code": code, "status": {"$in": list(USED_STATUSES + INCHECKOUT_STATUSES)}},
        _NO_OID,
    ).sort("created_at", DESCENDING).limit(limit)
    return await cur.to_list(length=None)


def state_of(coupon: Dict[str, Any]) -> str:
    """ACTIVE / EXPIRED / DELETED (limit handled separately)."""
    if coupon.get("status") == DELETED:
        return DELETED
    exp = aware(coupon.get("expires_at"))
    if exp and exp <= _now():
        return "EXPIRED"
    return ACTIVE


def applies_to(coupon: Dict[str, Any], product_id: int) -> bool:
    return bool(coupon.get("all_products")) or product_id in (coupon.get("product_ids") or [])


async def validate(code: str, user_id: int, product: Dict[str, Any]
                   ) -> Tuple[Optional[Dict[str, Any]], str]:
    """
    Check a coupon for (user, product).
    Returns (coupon, "") when usable, else (coupon_or_None, reason) with reason in:
    invalid / expired / wrong_product / used / limit / not_applicable
    """
    coupon = await get_coupon(code)
    if not coupon or coupon.get("status") == DELETED:
        return None, "invalid"
    if state_of(coupon) == "EXPIRED":
        return coupon, "expired"
    if not applies_to(coupon, product["id"]):
        return coupon, "wrong_product"
    if await user_has_used(coupon["code"], user_id):
        return coupon, "used"
    if coupon.get("max_users"):
        used, paying = await usage_counts(coupon["code"], exclude_user=user_id)
        if used + paying >= int(coupon["max_users"]):
            return coupon, "limit"
    final, discount = apply_discount(coupon, float(product["price"]))
    if discount <= 0:
        return coupon, "not_applicable"
    return coupon, ""


def order_snapshot(coupon: Dict[str, Any], original: float, final: float, discount: float
                   ) -> Dict[str, Any]:
    """What is stored inside the order document (`coupon` field)."""
    return {
        "code": coupon["code"], "kind": coupon["kind"], "value": float(coupon["value"]),
        "label": fmt_discount(coupon), "original_price": float(original),
        "final_price": float(final), "discount_amount": float(discount),
    }
