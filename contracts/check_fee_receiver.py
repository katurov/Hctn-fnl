"""
Check the state of the shared fee-receiver wallet.

Shows: pubkey, current SOL balance, USD value, and how many projects
have already nominated it as fee_receiver.

Standalone usage:
    python contracts/check_fee_receiver.py

Library usage:
    import asyncio
    from contracts.check_fee_receiver import check_fee_receiver
    info = asyncio.run(check_fee_receiver())
"""
import asyncio
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from common import (
    FEE_RECEIVER_PATH,
    LAMPORTS_PER_SOL,
    SOL_USD_RATE,
    RPC_URL,
    get_conn,
    lamports_to_sol,
    load_fee_receiver,
    make_client_and_provider,
    setup_logging,
    sol_to_usd,
)

log = logging.getLogger(__name__)


def _count_contracts_in_db(pubkey_str: str) -> tuple[int, int]:
    """
    Return (total_contracts, funded_contracts) that reference this fee_receiver.
    Returns (0, 0) if the DB or column doesn't exist yet.
    """
    try:
        conn = get_conn()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT COUNT(*) FROM topics WHERE contract_fee_receiver = ?",
            (pubkey_str,),
        )
        total = cursor.fetchone()[0]
        cursor.execute(
            "SELECT COUNT(*) FROM topics WHERE contract_fee_receiver = ? "
            "AND contract_funded_at IS NOT NULL",
            (pubkey_str,),
        )
        funded = cursor.fetchone()[0]
        conn.close()
        return total, funded
    except Exception:
        return 0, 0


def _sum_fees_in_db(pubkey_str: str) -> float:
    """
    Sum the expected service fees (10%) across all funded contracts
    that reference this fee_receiver. Returns total SOL.
    """
    try:
        conn = get_conn()
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT COALESCE(SUM(contract_amount_sol * 0.10), 0)
            FROM topics
            WHERE contract_fee_receiver = ?
              AND contract_funded_at IS NOT NULL
            """,
            (pubkey_str,),
        )
        result = cursor.fetchone()[0]
        conn.close()
        return float(result)
    except Exception:
        return 0.0


async def check_fee_receiver() -> dict:
    """
    Display fee-receiver wallet info: key file, balance, and DB statistics.
    """
    log.info("=" * 64)
    log.info("FEE RECEIVER WALLET STATUS")
    log.info("=" * 64)

    # ── Key file ──────────────────────────────────────────────────────────────
    log.info("[FILE] Key file: %s", FEE_RECEIVER_PATH)

    if not FEE_RECEIVER_PATH.exists():
        log.error("[FILE] fee_receiver.keys not found!")
        log.error("       Run: python contracts/generate_fee_receiver.py")
        return {"error": "key file not found"}

    kp     = load_fee_receiver()
    pubkey = kp.pubkey()
    pubkey_str = str(pubkey)

    log.info("[FILE] Public key  : %s", pubkey_str)
    log.info("[FILE] Key file OK (private key loaded)")

    # ── On-chain balance ──────────────────────────────────────────────────────
    log.info("")
    log.info("─── On-chain balance (%s) ───", RPC_URL)

    rpc_client, _ = await make_client_and_provider(kp)
    try:
        bal_resp = await rpc_client.get_balance(pubkey)
        balance_lamps = bal_resp.value
        balance_sol   = lamports_to_sol(balance_lamps)
        balance_usd   = sol_to_usd(balance_sol)

        log.info("  Address   : %s", pubkey_str)
        log.info("  Balance   : %d lamports", balance_lamps)
        log.info("            : %.9f SOL", balance_sol)
        log.info("            : $%.2f USD  (at $%.2f/SOL)", balance_usd, SOL_USD_RATE)

        if balance_lamps == 0:
            log.info("  [NOTE] Zero balance — no fees collected yet on this network.")

    except Exception as exc:
        log.error("  [ERROR] Could not fetch balance: %s", exc)
        log.error("          Is the localnet running?")
        balance_lamps = None
        balance_sol   = None
        balance_usd   = None
    finally:
        await rpc_client.close()

    # ── DB statistics ─────────────────────────────────────────────────────────
    log.info("")
    log.info("─── Database statistics ─────────────────────────────────────")
    total_contracts, funded_contracts = _count_contracts_in_db(pubkey_str)
    expected_fees_sol = _sum_fees_in_db(pubkey_str)
    expected_fees_usd = sol_to_usd(expected_fees_sol)

    log.info("  Contracts created with this fee_receiver : %d", total_contracts)
    log.info("  Contracts funded (escrow locked)         : %d", funded_contracts)
    log.info("  Expected fees (10%% of funded escrows)   : %.6f SOL  ($%.2f)",
             expected_fees_sol, expected_fees_usd)

    if funded_contracts > 0 and balance_sol is not None:
        collected = balance_sol
        log.info("  Fees collected so far (actual balance)   : %.6f SOL  ($%.2f)",
                 collected, sol_to_usd(collected))

    log.info("=" * 64)

    return {
        "pubkey":           pubkey_str,
        "key_file":         str(FEE_RECEIVER_PATH),
        "balance_lamports": balance_lamps,
        "balance_sol":      balance_sol,
        "balance_usd":      balance_usd,
        "total_contracts":  total_contracts,
        "funded_contracts": funded_contracts,
        "expected_fees_sol": expected_fees_sol,
        "expected_fees_usd": expected_fees_usd,
    }


if __name__ == "__main__":
    setup_logging()
    asyncio.run(check_fee_receiver())
