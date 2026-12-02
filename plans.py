"""
Order plans (Single / Double / Triple / 5 Order / All Select), bundle pricing and
small helpers for orders that contain more than one product.

Pure Python (no database / Telegram imports) so it can be used everywhere.

To change a plan's special price WITHOUT editing code, the owner can use:
    /Setplanprice double 699
(see handlers/admin.py). The numbers below are only the defaults.
"""

from typing import Any, Dict, List, Optional, Tuple

# key      : used inside callback buttons (keep it short, letters only)
# max      : how many products can be selected (None = every available product)
# price    : special price when `max` products are selected (None = sum of product prices)
DEFAULT_PLANS: List[Dict[str, Any]] = [
    {"key": "single", "label": "Single Buy",   "emoji": "1️⃣", "max": 1,    "price": None},
    {"key": "double", "label": "Double Order", "emoji": "2️⃣", "max": 2,    "price": 699.0},
    {"key": "triple", "label": "Triple Order", "emoji": "3️⃣", "max": 3,    "price": 899.0},
    {"key": "five",   "label": "5 Order",      "emoji": "5️⃣", "max": 5,    "price": 1199.0},
    {"key": "all",    "label": "All Select",   "emoji": "🌟", "max": None, "price": 5000.0},
]


def build_plans(overrides: Optional[Dict[str, float]] = None) -> List[Dict[str, Any]]:
    """Default plans with the owner's saved price overrides applied."""
    overrides = overrides or {}
    plans = []
    for p in DEFAULT_PLANS:
        plan = dict(p)
        if plan["price"] is not None and plan["key"] in overrides:
            try:
                plan["price"] = float(overrides[plan["key"]])
            except (TypeError, ValueError):
                pass
        plans.append(plan)
    return plans


def get_plan(plans: List[Dict[str, Any]], key: str) -> Optional[Dict[str, Any]]:
    for p in plans:
        if p["key"] == key:
            return p
    return None


def plan_limit(plan: Dict[str, Any], available_count: int) -> int:
    """How many products can be picked in this plan right now."""
    return plan["max"] if plan["max"] is not None else available_count


def price_for(plan: Dict[str, Any], selected: List[Dict[str, Any]],
              available_count: int) -> Tuple[float, bool, float]:
    """
    Returns (price_to_pay, special_price_applied, normal_sum).

    The special price applies when the user selected the FULL pack
    (2 of 2, 3 of 3, 5 of 5, or every available product in "All Select").
    Anything less is charged at the normal product prices. The special price is
    never higher than the normal sum.
    """
    n = len(selected)
    total = float(sum(float(p["price"]) for p in selected))
    if n == 0:
        return 0.0, False, 0.0
    special = plan.get("price")
    limit = plan_limit(plan, available_count)
    if special is not None and limit and n == limit and float(special) < total:
        return float(special), True, total
    return total, False, total


def ordinal(n: int) -> str:
    """1 -> 1st, 2 -> 2nd, 11 -> 11th, 64 -> 64th"""
    if 10 <= n % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def order_items(order: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    The products inside an order. New orders store them in `items`; old
    (single-product) orders are converted on the fly.
    """
    items = order.get("items")
    if items:
        return items
    return [{
        "product_id": order.get("product_id"),
        "product_code": order.get("product_code"),
        "product_name": order.get("product_name") or "Unknown",
        "price": order.get("total_price"),
        "key": order.get("delivered_key"),
    }]


def is_multi(order: Dict[str, Any]) -> bool:
    return len(order_items(order)) > 1


def chunk_lines(lines: List[str], limit: int = 3500) -> List[str]:
    """Join lines into messages that stay below Telegram's 4096-character limit."""
    chunks, cur, size = [], [], 0
    for line in lines:
        add = len(line) + 1
        if cur and size + add > limit:
            chunks.append("\n".join(cur))
            cur, size = [], 0
        cur.append(line)
        size += add
    if cur:
        chunks.append("\n".join(cur))
    return chunks
