"""
Script 2 – Fund an escrow contract (client side) on Solana Localnet.

Creates a fresh client wallet, airdrops 10 SOL to it, then calls fund_contract
to lock the escrow amount in the vault PDA.

Standalone usage:
    python contracts/fund_contract.py --project-id 42

Library usage:
    import asyncio
    from contracts.fund_contract import fund_contract
    result = asyncio.run(fund_contract(project_id=42))
"""
import argparse
import asyncio
import logging
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(__file__))

from anchorpy import Context
from solders.keypair import Keypair
from solders.pubkey import Pubkey
from solders.system_program import ID as SYS_PROGRAM_ID

from common import (
    LAMPORTS_PER_SOL,
    SOL_USD_RATE,
    airdrop,
    get_pda_sync,
    get_program,
    keypair_from_json,
    keypair_to_json,
    lamports_to_sol,
    load_topic,
    make_client_and_provider,
    parse_status,
    setup_logging,
    update_topic,
)

log = logging.getLogger(__name__)

CLIENT_AIRDROP_SOL   = 10          # how much SOL to airdrop to the client wallet
CLIENT_AIRDROP_LAMPS = CLIENT_AIRDROP_SOL * LAMPORTS_PER_SOL


async def fund_contract(project_id: int) -> dict:
    """
    Fund an existing escrow contract as the client.

    Steps:
      1. Load contract data from DB (must have been created first)
      2. Generate a fresh client keypair
      3. Airdrop 10 SOL to the client
      4. Connect and call fund_contract on-chain
      5. Verify on-chain status changed to Funded
      6. Save client wallet address + funding timestamp to DB

    Returns a dict with the client wallet, tx signature and amounts.
    """
    log.info("=" * 64)
    log.info("FUND CONTRACT  |  project_id=%d", project_id)
    log.info("=" * 64)

    # ── Step 1: Load contract data from DB ───────────────────────────────────
    log.info("[DB] Loading project %d …", project_id)
    topic = load_topic(project_id)
    log.info("[DB] Project: '%s'", topic.get("subject") or f"id={project_id}")

    contract_pda_str = topic.get("contract_pda")
    vault_pda_str    = topic.get("contract_vault_pda")
    amount_lamports  = topic.get("contract_amount_lamports")
    amount_sol       = topic.get("contract_amount_sol")
    amount_usd       = topic.get("contract_amount_usd")
    performer_json   = topic.get("contract_performer_wallet")

    if not contract_pda_str:
        raise RuntimeError(
            f"No contract found for project {project_id}. "
            "Run create_contract.py first."
        )
    if topic.get("contract_funded_at"):
        log.warning("[DB] Contract already funded at %s", topic["contract_funded_at"])
        log.warning("     client wallet: %s", topic.get("contract_client_wallet", "—"))
        log.warning("     Aborting to avoid double-funding.")
        return {
            "already_funded": True,
            "funded_at":      topic["contract_funded_at"],
        }

    contract_pda = Pubkey.from_string(contract_pda_str)
    vault_pda    = Pubkey.from_string(vault_pda_str)

    log.info("[DB] contract_pda    : %s", contract_pda)
    log.info("[DB] vault_pda       : %s", vault_pda)
    log.info("[DB] amount          : %.6f SOL  /  %d lamports  ($%.2f)",
             amount_sol, amount_lamports, amount_usd)

    # ── Step 2: Generate client keypair ──────────────────────────────────────
    client_kp = Keypair()
    log.info("[KEYS] New client wallet : %s", client_kp.pubkey())

    # ── Step 3: Airdrop 10 SOL to client ─────────────────────────────────────
    log.info("[RPC] Connecting to localnet …")

    # Use client keypair as the provider wallet (it pays for the tx)
    rpc_client, provider = await make_client_and_provider(client_kp)
    program = await get_program(provider)

    log.info("[RPC] Airdropping %d SOL to client …", CLIENT_AIRDROP_SOL)
    await airdrop(rpc_client, client_kp.pubkey(), CLIENT_AIRDROP_LAMPS)

    # Confirm balance
    balance_resp = await rpc_client.get_balance(client_kp.pubkey())
    balance_sol  = lamports_to_sol(balance_resp.value)
    log.info("[RPC] Client balance after airdrop: %.4f SOL", balance_sol)

    if balance_resp.value < amount_lamports:
        raise RuntimeError(
            f"Client balance ({balance_resp.value} lamports) is less than "
            f"contract amount ({amount_lamports} lamports). "
            "Increase CLIENT_AIRDROP_SOL."
        )

    # ── Step 4: Pre-funding on-chain state ───────────────────────────────────
    log.info("[CHAIN] Checking current contract state …")
    state_before = await program.account["ContractState"].fetch(contract_pda)
    status_before = parse_status(state_before.status)
    log.info("[CHAIN] Current status: %s", status_before)

    if status_before != "Created":
        raise RuntimeError(
            f"Contract status is '{status_before}', expected 'Created'. "
            "Cannot fund at this stage."
        )

    # ── Step 5: fund_contract ─────────────────────────────────────────────────
    log.info("[TX] Sending fund_contract …")
    log.info("     Transferring %d lamports (%.6f SOL / $%.2f) to vault …",
             amount_lamports, amount_sol, amount_usd)

    tx_sig = await program.rpc["fund_contract"](
        ctx=Context(
            accounts={
                "contract_state": contract_pda,
                "vault":          vault_pda,
                "client":         client_kp.pubkey(),
                "system_program": SYS_PROGRAM_ID,
            },
            signers=[client_kp],
        ),
    )
    log.info("[TX] fund_contract OK  |  signature: %s", tx_sig)

    # ── Step 6: Verify on-chain state ─────────────────────────────────────────
    log.info("[CHAIN] Fetching updated contract state …")
    state_after = await program.account["ContractState"].fetch(contract_pda)
    status_after = parse_status(state_after.status)
    log.info("[CHAIN] New status    : %s", status_after)
    log.info("[CHAIN] client_wallet : %s", state_after.client_wallet)

    # Verify vault balance
    vault_bal_resp = await rpc_client.get_balance(vault_pda)
    vault_sol      = lamports_to_sol(vault_bal_resp.value)
    log.info("[CHAIN] Vault balance : %.6f SOL (%d lamports)",
             vault_sol, vault_bal_resp.value)

    # Remaining client balance
    client_bal_resp = await rpc_client.get_balance(client_kp.pubkey())
    client_sol_after = lamports_to_sol(client_bal_resp.value)
    log.info("[CHAIN] Client balance after funding: %.4f SOL "
             "(started with %d SOL, paid %.6f SOL + fees)",
             client_sol_after,
             CLIENT_AIRDROP_SOL,
             amount_sol)

    if status_after != "Funded":
        log.error("[CHAIN] Unexpected status after funding: %s", status_after)

    # ── Step 7: Save to DB ────────────────────────────────────────────────────
    now = datetime.now(timezone.utc).isoformat()
    update_topic(
        project_id,
        contract_client_wallet = keypair_to_json(client_kp),
        contract_funded_at     = now,
        contract_status        = "funded",
    )
    log.info("[DB] Client wallet and funding timestamp saved (project_id=%d)", project_id)

    await rpc_client.close()

    result = {
        "project_id":      project_id,
        "client_wallet":   str(client_kp.pubkey()),
        "airdrop_sol":     CLIENT_AIRDROP_SOL,
        "amount_sol":      amount_sol,
        "amount_lamports": amount_lamports,
        "amount_usd":      amount_usd,
        "vault_balance_sol": vault_sol,
        "client_balance_sol": client_sol_after,
        "funded_at":       now,
        "tx_signature":    str(tx_sig),
    }

    log.info("=" * 64)
    log.info("CONTRACT FUNDED SUCCESSFULLY")
    log.info("  project_id    : %d",   project_id)
    log.info("  client wallet : %s",   result["client_wallet"])
    log.info("  airdrop       : %d SOL (localnet faucet)", CLIENT_AIRDROP_SOL)
    log.info("  funded amount : %.6f SOL  ($%.2f)", amount_sol, amount_usd)
    log.info("  vault balance : %.6f SOL", vault_sol)
    log.info("  client left   : %.4f SOL", client_sol_after)
    log.info("  funded at     : %s",   now)
    log.info("  tx            : %s",   result["tx_signature"])
    log.info("=" * 64)
    return result


# ── CLI entry point ───────────────────────────────────────────────────────────
def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description=(
            "Fund an existing Solana escrow contract as the client (Localnet). "
            "Creates a new wallet, airdrops 10 SOL, and calls fund_contract."
        )
    )
    p.add_argument(
        "--project-id", type=int, required=True,
        help="Project (topic) ID from sourcing.db",
    )
    return p


async def _main() -> None:
    setup_logging()
    args = _build_parser().parse_args()
    await fund_contract(args.project_id)


if __name__ == "__main__":
    asyncio.run(_main())
