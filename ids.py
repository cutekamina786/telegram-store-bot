"""
Random, human-friendly ID generators.

Order IDs  : 7 characters, letters + digits mixed  (example: K7MX2QA)
Product IDs: 5 characters, letters + digits mixed  (example: P4X9B)

Easily-confused characters (I, O, 0, 1) are left out so IDs are simple to read
and type (for /status, /approval, /RemoveProduct, ...).
"""

import secrets

_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ"   # no I, O
_DIGITS = "23456789"                    # no 0, 1
_POOL = _LETTERS + _DIGITS


def _gen(length: int) -> str:
    """Random code of `length` chars that always has >= 1 letter AND >= 1 digit."""
    while True:
        code = "".join(secrets.choice(_POOL) for _ in range(length))
        if any(c in _LETTERS for c in code) and any(c in _DIGITS for c in code):
            return code


def gen_order_code() -> str:
    return _gen(7)


def gen_product_code() -> str:
    return _gen(5)
