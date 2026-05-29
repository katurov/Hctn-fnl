"""
Script 1 – Create a new escrow contract on Solana Localnet.

Standalone usage:
    python contracts/create_contract.py --project-id 42 --amount-usd 500

Library usage:
    import asyncio
    from contracts.create_contract import create_contract
    result = asyncio.run(create_contract(project_id=42, amount_usd=500.0))
"""
import argparse
import asyncio
import logging
import os
import random
import sys
from datetime import datetime, timezone

# Allow running as both a standalone script and an importable module.
sys.path.insert(0, os.path.dirname(__file__))

from anchorpy import Context
from solders.keypair import Keypair
from solders.system_program import ID as SYS_PROGRAM_ID

from common import (
    LAMPORTS_PER_SOL,
    SOL_USD_RATE,
    airdrop,
    ensure_columns,
    get_pda_sync,
    get_program,
    keypair_to_json,
    lamports_to_sol,
    load_fee_receiver,
    load_topic,
    make_client_and_provider,
    parse_status,
    setup_logging,
    update_topic,
    usd_to_lamports,
)

log = logging.getLogger(__name__)


async def create_contract(project_id: int, amount_usd: float) -> dict:
    """
    Initialise an escrow contract on-chain for the given project.

    Steps:
      1. Ensure DB columns exist
      2. Check the project exists and has no contract yet
      3. Convert USD → lamports using fixed SOL/USD rate
      4. Generate performer, vault-authority and fee-receiver keypairs
      5. Derive contract PDA and vault PDA from a random task_id
      6. Airdrop a small amount to the performer (covers rent)
      7. Call init_contract on-chain
      8. Verify the created on-chain state
      9. Persist all addresses and keys to the DB

    Returns a dict with all created addresses / metadata.
    """
    log.info("=" * 64)
    log.info("CREATE CONTRACT  |  project_id=%d  |  amount=$%.2f USD",
             project_id, amount_usd)
    log.info("=" * 64)

    # ── Step 1: DB columns ────────────────────────────────────────────────────
    log.info("[DB] Ensuring contract columns exist …")
    ensure_columns()

    # ── Step 2: Load project ──────────────────────────────────────────────────
    log.info("[DB] Loading project %d …", project_id)
    topic = load_topic(project_id)
    log.info("[DB] Project: '%s'", topic.get("subject") or f"id={project_id}")

    if topic.get("contract_pda"):
        log.warning("[DB] A contract already exists for this project!")
        log.warning("     contract_pda : %s", topic["contract_pda"])
        log.warning("     To re-create, clear the contract_pda column and retry.")
        return {
            "contract_pda": topic["contract_pda"],
            "vault_pda":    topic["contract_vault_pda"],
            "already_existed": True,
        }

    # ── Step 3: Amount conversion ─────────────────────────────────────────────
    amount_lamports = usd_to_lamports(amount_usd)
    amount_sol      = lamports_to_sol(amount_lamports)
    log.info("[AMOUNT] $%.2f USD  →  %.6f SOL  →  %d lamports",
             amount_usd, amount_sol, amount_lamports)
    log.info("[AMOUNT] Fixed exchange rate: $%.2f / SOL", SOL_USD_RATE)

    # ── Step 4: Generate keypairs ─────────────────────────────────────────────
    performer_kp        = Keypair()
    vault_authority_kp  = Keypair()
    fee_receiver_kp     = load_fee_receiver()   # shared system wallet, loaded from fee_receiver.keys
    log.info("[KEYS] performer       : %s", performer_kp.pubkey())
    log.info("[KEYS] vault_authority : %s", vault_authority_kp.pubkey())
    log.info("[KEYS] fee_receiver    : %s (shared system wallet)", fee_receiver_kp.pubkey())

    # ── Step 5: PDA derivation ────────────────────────────────────────────────
    task_id      = random.randint(100_000, 99_999_999)
    contract_pda, vault_pda = get_pda_sync(task_id)
    log.info("[PDA] task_id      : %d", task_id)
    log.info("[PDA] contract_pda : %s", contract_pda)
    log.info("[PDA] vault_pda    : %s", vault_pda)

    # ── Step 6: Connect + airdrop ─────────────────────────────────────────────
    log.info("[RPC] Connecting to localnet at %s …",
             __import__("common").RPC_URL)
    client, provider = await make_client_and_provider(performer_kp)
    program = await get_program(provider)

    # Performer needs rent for the contract_state PDA (~0.003 SOL) + tx fee
    RENT_BUFFER = 10_000_000   # 0.01 SOL
    await airdrop(client, performer_kp.pubkey(), RENT_BUFFER)

    # ── Step 7: init_contract ─────────────────────────────────────────────────
    task_url = f"https://app.example.com/project/{project_id}"
    log.info("[TX] Sending init_contract …")
    log.info("     task_id=%d  url=%s  amount=%d lamports",
             task_id, task_url, amount_lamports)

    tx_sig = await program.rpc["init_contract"](
        task_id,
        task_url,
        amount_lamports,
        vault_authority_kp.pubkey(),
        fee_receiver_kp.pubkey(),
        ctx=Context(
            accounts={
                "contract_state": contract_pda,
                "performer":      performer_kp.pubkey(),
                "system_program": SYS_PROGRAM_ID,
            },
            signers=[performer_kp],
        ),
    )
    log.info("[TX] init_contract OK  |  signature: %s", tx_sig)

    # ── Step 8: Verify on-chain state ─────────────────────────────────────────
    log.info("[CHAIN] Fetching on-chain contract state …")
    from anchorpy.error import AccountDoesNotExistError
    try:
        state = await program.account["ContractState"].fetch(contract_pda)
    except AccountDoesNotExistError:
        log.warning("[CHAIN] Account not found immediately, retrying after 2s...")
        await asyncio.sleep(2)
        state = await program.account["ContractState"].fetch(contract_pda)
    
    status_str = parse_status(state.status)
    log.info("[CHAIN] status         : %s", status_str)
    log.info("[CHAIN] amount         : %d lamports (%.6f SOL / $%.2f)",
             state.amount,
             lamports_to_sol(state.amount),
             lamports_to_sol(state.amount) * SOL_USD_RATE)
    log.info("[CHAIN] performer      : %s", state.performer_wallet)
    log.info("[CHAIN] vault_authority: %s", state.vault_authority)
    log.info("[CHAIN] fee_receiver   : %s", state.fee_receiver)

    if status_str != "Created":
        log.error("[CHAIN] Unexpected status after init: %s", status_str)

    # ── Step 9: Persist to DB ─────────────────────────────────────────────────
    now = datetime.now(timezone.utc).isoformat()
    update_topic(
        project_id,
        contract_task_id                = task_id,
        contract_pda                    = str(contract_pda),
        contract_vault_pda              = str(vault_pda),
        contract_performer_wallet       = keypair_to_json(performer_kp),
        contract_vault_authority_wallet = keypair_to_json(vault_authority_kp),
        contract_fee_receiver           = str(fee_receiver_kp.pubkey()),
        contract_amount_usd             = amount_usd,
        contract_amount_sol             = amount_sol,
        contract_amount_lamports        = amount_lamports,
        contract_created_at             = now,
        contract_status                 = "created",
    )
    log.info("[DB] Contract data saved (project_id=%d)", project_id)

    await client.close()

    result = {
        "project_id":      project_id,
        "task_id":         task_id,
        "contract_pda":    str(contract_pda),
        "vault_pda":       str(vault_pda),
        "amount_usd":      amount_usd,
        "amount_sol":      amount_sol,
        "amount_lamports": amount_lamports,
        "performer":       str(performer_kp.pubkey()),
        "vault_authority": str(vault_authority_kp.pubkey()),
        "fee_receiver":    str(fee_receiver_kp.pubkey()),
        "created_at":      now,
        "tx_signature":    str(tx_sig),
    }

    log.info("=" * 64)
    log.info("CONTRACT CREATED SUCCESSFULLY")
    log.info("  project_id   : %d", project_id)
    log.info("  contract_pda : %s", result["contract_pda"])
    log.info("  vault_pda    : %s", result["vault_pda"])
    log.info("  amount       : $%.2f  /  %.6f SOL  /  %d lamports",
             amount_usd, amount_sol, amount_lamports)
    log.info("  tx           : %s", result["tx_signature"])
    log.info("=" * 64)
    return result


# ── CLI entry point ───────────────────────────────────────────────────────────
def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Create a Solana escrow contract for a project (Localnet)."
    )
    p.add_argument(
        "--project-id", type=int, required=True,
        help="Project (topic) ID from sourcing.db",
    )
    p.add_argument(
        "--amount-usd", type=float, required=True,
        help="Contract amount in US dollars (converted to SOL at $81.62/SOL)",
    )
    return p


async def _main() -> None:
    setup_logging()
    args = _build_parser().parse_args()
    await create_contract(args.project_id, args.amount_usd)


if __name__ == "__main__":
    asyncio.run(_main())
