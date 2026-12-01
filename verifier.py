"""
Automatic payment verification (BharatPe merchant API).

How it works
------------
The customer pays (PhonePe / Google Pay / Paytm - any UPI app) and sends the
12-digit UTR. The bank reference number (UTR) is the same in every UPI app, so
we look for that UTR in the BharatPe merchant transaction list and check:

    * transaction type  = PAYMENT_RECV and status = SUCCESS
    * bankReferenceNo   = the UTR the customer sent
    * amount            = the product price
    * paid AFTER the order was created (old payments cannot be re-used)

IMPORTANT: the BharatPe API only lists payments that were received on your
BharatPe merchant QR / UPI ID. Payments sent to any other UPI ID can not be
seen here - those orders automatically fall back to manual approval.
"""

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Tuple

import httpx

import config

logger = logging.getLogger(__name__)

_IST = timezone(timedelta(hours=5, minutes=30))
_USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 10; Mobile) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/112.0.0.0 Mobile Safari/537.36"
)

# Result codes
MATCH = "MATCH"
NOT_FOUND = "NOT_FOUND"
AMOUNT_MISMATCH = "AMOUNT_MISMATCH"
OLD_TXN = "OLD_TXN"
API_ERROR = "API_ERROR"
DISABLED = "DISABLED"


@dataclass
class VerifyResult:
    status: str
    utr: str = ""
    amount: Optional[float] = None
    paid_at: Optional[datetime] = None
    payer_vpa: str = ""
    detail: str = ""

    @property
    def ok(self) -> bool:
        return self.status == MATCH


def is_enabled() -> bool:
    return config.AUTO_VERIFY_ENABLED


async def _fetch_transactions(client: httpx.AsyncClient) -> Tuple[Optional[List[dict]], str]:
    """Returns (transactions, error). transactions is None when the API call failed."""
    today = datetime.now(_IST)
    params = {
        "module": "PAYMENT_QR",
        "merchantId": config.BHARATPE_MERCHANT_ID,
        "sDate": (today - timedelta(days=2)).strftime("%Y-%m-%d"),
        "eDate": today.strftime("%Y-%m-%d"),
    }
    headers = {"token": config.BHARATPE_TOKEN, "User-Agent": _USER_AGENT}
    if config.BHARATPE_COOKIE:
        headers["Cookie"] = config.BHARATPE_COOKIE
    try:
        resp = await client.get(config.BHARATPE_API_URL, params=params, headers=headers)
    except httpx.HTTPError as exc:
        return None, f"network error: {exc!r}"

    if resp.status_code in (401, 403):
        return None, f"authentication failed (HTTP {resp.status_code}) - token/cookie expired?"
    try:
        data = resp.json()
    except ValueError:
        return None, f"invalid response (HTTP {resp.status_code})"

    if data.get("status") and str(data.get("message", "")).upper() == "SUCCESS":
        txns = (data.get("data") or {}).get("transactions") or []
        logger.info("BharatPe: %d transactions fetched", len(txns))
        return txns, ""
    return None, f"API said: {data.get('message')!r} (HTTP {resp.status_code})"


def _match(txns: List[dict], utr: str, expected_amount: float, not_before: datetime) -> VerifyResult:
    if not_before.tzinfo is None:
        not_before = not_before.replace(tzinfo=timezone.utc)

    for tx in txns:
        if tx.get("type") != "PAYMENT_RECV" or tx.get("status") != "SUCCESS":
            continue
        if str(tx.get("bankReferenceNo", "")).strip().upper() != utr:
            continue

        # UTR found - now validate amount + time
        try:
            amount = float(tx.get("amount", 0))
        except (TypeError, ValueError):
            amount = 0.0
        try:
            paid_at = datetime.fromtimestamp(int(tx.get("paymentTimestamp", 0)) / 1000, tz=timezone.utc)
        except (TypeError, ValueError, OSError):
            paid_at = None

        result = VerifyResult(
            status=MATCH, utr=utr, amount=amount, paid_at=paid_at,
            payer_vpa=str(tx.get("payerVpa", "") or ""),
        )
        if abs(amount - float(expected_amount)) > 0.01:
            result.status = AMOUNT_MISMATCH
            result.detail = f"paid {amount:.2f}, expected {float(expected_amount):.2f}"
        elif paid_at is None or paid_at < not_before:
            result.status = OLD_TXN
            result.detail = "payment is older than this order"
        return result

    return VerifyResult(status=NOT_FOUND, utr=utr)


async def verify_utr(utr: str, expected_amount: float, not_before: datetime) -> VerifyResult:
    """
    Look for `utr` in BharatPe. The API can lag a few seconds behind the bank,
    so we check up to AUTO_VERIFY_POLLS times, AUTO_VERIFY_POLL_INTERVAL s apart.
    """
    if not config.AUTO_VERIFY_ENABLED:
        return VerifyResult(status=DISABLED, utr=utr)

    utr = utr.strip().upper()
    async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
        for i in range(config.AUTO_VERIFY_POLLS):
            txns, err = await _fetch_transactions(client)
            if txns is None:
                logger.warning("BharatPe verify failed: %s", err)
                return VerifyResult(status=API_ERROR, utr=utr, detail=err)
            result = _match(txns, utr, expected_amount, not_before)
            if result.status != NOT_FOUND:
                return result
            if i < config.AUTO_VERIFY_POLLS - 1:
                await asyncio.sleep(config.AUTO_VERIFY_POLL_INTERVAL)
    return VerifyResult(status=NOT_FOUND, utr=utr)
