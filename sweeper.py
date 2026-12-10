#!/usr/bin/env python3
"""
BTCPay hot wallet auto-sweeper.

Polls every store visible to the API key, and if the confirmed on-chain
balance is above a threshold, sends the entire balance to a destination
address using the BTCPay Greenfield API.

Environment variables (set them in the environment or in a .env file
next to this script):
    BTCPAY_URL        Base URL of your BTCPay server, e.g. https://btcpay.example.com
    BTCPAY_API_KEY    API key with canviewstoresettings + canmodifystoresettings
    SWEEP_ADDRESS     Destination address to send funds to
    MIN_SWEEP_BTC     Minimum confirmed balance (in BTC) to trigger a sweep (default 0.0001)
    FEE_RATE          Fee rate in sat/vB (default 2)
    POLL_SECONDS      Seconds between checks (default 30)
    COOLDOWN_SECONDS  Seconds to wait before sweeping the same store again (default 600)
    DRY_RUN           "true" (default) only logs; set to "false" to actually send
"""

import logging
import os
import sys
import time
from decimal import Decimal

import requests
from dotenv import load_dotenv

load_dotenv()  # reads .env from this directory; real env vars take precedence

# ----------------------------- Configuration -----------------------------

BTCPAY_URL = os.environ.get("BTCPAY_URL", "").rstrip("/")
API_KEY = os.environ.get("BTCPAY_API_KEY", "")
SWEEP_ADDRESS = os.environ.get("SWEEP_ADDRESS", "")
CRYPTO_CODE = "BTC"  # BTCPay uses "BTC" for testnet/regtest too
MIN_SWEEP_BTC = Decimal(os.environ.get("MIN_SWEEP_BTC", "0.0001"))
FEE_RATE = float(os.environ.get("FEE_RATE", "2"))
POLL_SECONDS = int(os.environ.get("POLL_SECONDS", "30"))
COOLDOWN_SECONDS = int(os.environ.get("COOLDOWN_SECONDS", "600"))
DRY_RUN = os.environ.get("DRY_RUN", "true").lower() != "false"

HEADERS = {
    "Authorization": f"token {API_KEY}",
    "Content-Type": "application/json",
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("sweeper")

# store_id -> timestamp of last sweep attempt (prevents double-sweeping
# while the previous transaction is still unconfirmed)
last_sweep = {}


# ------------------------------ API helpers ------------------------------

def api(method, path, **kwargs):
    """Perform a request against the BTCPay Greenfield API."""
    url = f"{BTCPAY_URL}/api/v1{path}"
    return requests.request(method, url, headers=HEADERS, timeout=30, **kwargs)


def get_stores():
    """Return all stores accessible with the API key."""
    resp = api("GET", "/stores")
    resp.raise_for_status()
    return resp.json()


def get_wallet_balance(store_id):
    """
    Return the confirmed balance (Decimal, in BTC) of the store's on-chain
    wallet, or None if the store has no wallet configured.
    """
    path = f"/stores/{store_id}/payment-methods/OnChain/{CRYPTO_CODE}/wallet"
    resp = api("GET", path)
    if resp.status_code == 404:
        return None  # no on-chain wallet set up for this store
    resp.raise_for_status()
    data = resp.json()
    return Decimal(str(data.get("confirmedBalance", "0")))


def sweep_wallet(store_id, amount):
    """
    Send `amount` BTC (the full confirmed balance) to SWEEP_ADDRESS.
    The fee is subtracted from the amount so nothing is left behind.
    Note: BTCPay's API really spells this field "substractFromAmount".
    """
    path = f"/stores/{store_id}/payment-methods/OnChain/{CRYPTO_CODE}/wallet/transactions"
    payload = {
        "destinations": [
            {
                "destination": SWEEP_ADDRESS,
                "amount": str(amount),
                "substractFromAmount": True,
            }
        ],
        "feeRate": FEE_RATE,
        "proceedWithPayjoin": False,
        "proceedWithBroadcast": True,
        "noChange": True,
        "excludeUnconfirmed": True,
    }
    resp = api("POST", path, json=payload)
    if resp.status_code >= 400:
        log.error("Sweep failed for store %s: HTTP %s %s",
                  store_id, resp.status_code, resp.text)
        return None
    return resp.json()


# ------------------------------- Main loop -------------------------------

def check_store(store):
    store_id = store["id"]
    name = store.get("name", store_id)

    # Respect cooldown after a recent sweep
    if time.time() - last_sweep.get(store_id, 0) < COOLDOWN_SECONDS:
        return

    balance = get_wallet_balance(store_id)
    if balance is None:
        log.debug("Store %s has no on-chain wallet, skipping", name)
        return

    log.info("Store '%s' confirmed balance: %s BTC", name, balance)

    if balance < MIN_SWEEP_BTC:
        return

    if DRY_RUN:
        log.info("[DRY RUN] Would sweep %s BTC from '%s' to %s",
                 balance, name, SWEEP_ADDRESS)
        last_sweep[store_id] = time.time()
        return

    result = sweep_wallet(store_id, balance)
    last_sweep[store_id] = time.time()
    if result:
        log.info("Swept %s BTC from '%s'. Tx hash: %s",
                 balance, name, result.get("transactionHash"))


def main():
    missing = [
        n for n, v in [
            ("BTCPAY_URL", BTCPAY_URL),
            ("BTCPAY_API_KEY", API_KEY),
            ("SWEEP_ADDRESS", SWEEP_ADDRESS),
        ] if not v
    ]
    if missing:
        log.error("Missing required environment variables: %s", ", ".join(missing))
        sys.exit(1)

    log.info("Starting sweeper (dry_run=%s, min=%s BTC, fee=%s sat/vB)",
             DRY_RUN, MIN_SWEEP_BTC, FEE_RATE)

    while True:
        try:
            for store in get_stores():
                try:
                    check_store(store)
                except requests.RequestException as exc:
                    log.error("Error checking store %s: %s", store.get("id"), exc)
        except requests.RequestException as exc:
            log.error("Could not list stores: %s", exc)
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log.info("Stopped.")