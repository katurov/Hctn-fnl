"""
Script 3 – Check the current state of an escrow contract on Solana Localnet.

Standalone usage:
    python contracts/check_contract.py --project-id 42

Library usage:
    import asyncio
    from contracts.check_contract import check_contract
    info = asyncio.run(check_contract(project_id=42))
"""
import argparse
import asyncio
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from solders.pubkey import Pubkey

from common import (
    LAMPORTS_PER_SOL,
    SOL_USD_RATE,
    get_program,
    keypair_from_json,
    lamports_to_sol,
    load_topic,
    make_client_and_provider,
    parse_status,
    setup_logging,
    sol_to_usd,
)

log = logging.getLogger(__name__)

# Share percentages as stored in the contract
ADVANCE_SHARE  = 30
PAYMENT_SHARE  = 60
SERVICE_SHARE  = 10


def _fmt_lamports(lamports: int) -> str:
    sol = lamports_to_sol(lamports)
    usd = sol_to_usd(sol)
    return f"{lamports:>14,} lamps  =  {sol:.6f} SOL  =  ${usd:.2f}"


async def check_contract(project_id: int) -> dict:
    """
    Fetch and display full contract status from both the DB and the chain.

    Returns a dict combining DB metadata and live on-chain data.
    """
    log.info("=" * 64)
    log.info("CONTRACT STATUS  |  project_id=%d", project_id)
    log.info("=" * 64)

    # ── DB record ─────────────────────────────────────────────────────────────
    log.info("[DB] Loading project %d …", project_id)
    topic = load_topic(project_id)
    log.info("[DB] Project title: '%s'", topic.get("subject") or f"id={project_id}")

    contract_pda_str = topic.get("contract_pda")
    vault_pda_str    = topic.get("contract_vault_pda")

    log.info("")
    log.info("─── Database record ─────────────────────────────────────────")
    log.info("  contract_pda          : %s", contract_pda_str or "—  (not created yet)")
    log.info("  vault_pda             : %s", vault_pda_str    or "—")
    log.info("  task_id (on-chain)    : %s", topic.get("contract_task_id") or "—")
    log.info("  amount (USD)          : %s", f"${topic['contract_amount_usd']:.2f}"
             if topic.get("contract_amount_usd") else "—")
    log.info("  amount (SOL)          : %s", f"{topic['contract_amount_sol']:.6f} SOL"
             if topic.get("contract_amount_sol") else "—")
    log.info("  amount (lamports)     : %s", f"{topic['contract_amount_lamports']:,}"
             if topic.get("contract_amount_lamports") else "—")
    log.info("  created_at            : %s", topic.get("contract_created_at") or "—")
    log.info("  funded_at             : %s", topic.get("contract_funded_at")  or "—  (not funded yet)")
    log.info("  local status          : %s", topic.get("contract_status")     or "—")
    log.info("  performer wallet      : %s", _pubkey_from_stored(topic.get("contract_performer_wallet")))
    log.info("  vault_authority       : %s", _pubkey_from_stored(topic.get("contract_vault_authority_wallet")))
    log.info("  fee_receiver          : %s", topic.get("contract_fee_receiver") or "—")
    log.info("  client wallet         : %s", _pubkey_from_stored(topic.get("contract_client_wallet")))

    if not contract_pda_str:
        log.info("")
        log.info("No on-chain contract for this project yet.")
        log.info("Run create_contract.py first.")
        return {"project_id": project_id, "on_chain": None}

    contract_pda = Pubkey.from_string(contract_pda_str)
    vault_pda    = Pubkey.from_string(vault_pda_str)

    # ── On-chain data ─────────────────────────────────────────────────────────
    log.info("")
    log.info("─── On-chain state ──────────────────────────────────────────")

    rpc_client, provider = await make_client_and_provider()
    program = await get_program(provider)

    # Contract state account
    try:
        state = await program.account["ContractState"].fetch(contract_pda)
        chain_ok = True
    except Exception as exc:
        log.error("[CHAIN] Failed to fetch contract state: %s", exc)
        log.error("        Is the localnet running? Program deployed?")
        await rpc_client.close()
        return {"project_id": project_id, "on_chain": None, "error": str(exc)}

    status_str     = parse_status(state.status)
    amount_sol     = lamports_to_sol(state.amount)
    amount_usd_val = sol_to_usd(amount_sol)
    advance_lamps  = int(state.amount * ADVANCE_SHARE  / 100)
    payment_lamps  = int(state.amount * PAYMENT_SHARE  / 100)
    service_lamps  = int(state.amount * SERVICE_SHARE  / 100)

    log.info("  status              : %s", status_str)
    log.info("  task_id             : %d", state.task_id)
    log.info("  task_url            : %s", state.task_url)
    log.info("  amount              : %s", _fmt_lamports(state.amount))
    log.info("  performer           : %s", state.performer_wallet)
    log.info("  client              : %s",
             state.client_wallet if str(state.client_wallet) != "11111111111111111111111111111111"
             else "—  (not set yet)")
    log.info("  vault_authority     : %s", state.vault_authority)
    log.info("  fee_receiver        : %s", state.fee_receiver)
    log.info("  advance_share       : %d%%  →  %s", state.advance_share,  _fmt_lamports(advance_lamps))
    log.info("  payment_share       : %d%%  →  %s", state.payment_share,  _fmt_lamports(payment_lamps))
    log.info("  service_share       : %d%%  →  %s", state.service_share,  _fmt_lamports(service_lamps))

    if hasattr(state, "dispute_deadline") and state.dispute_deadline:
        log.info("  dispute_deadline    : %d (unix ts)", state.dispute_deadline)
    if hasattr(state, "performer_signed"):
        log.info("  performer_signed    : %s", state.performer_signed)

    # Vault balance
    vault_bal_resp = await rpc_client.get_balance(vault_pda)
    vault_lamps    = vault_bal_resp.value
    vault_sol      = lamports_to_sol(vault_lamps)
    log.info("")
    log.info("─── Vault balance ───────────────────────────────────────────")
    log.info("  vault_pda   : %s", vault_pda)
    log.info("  balance     : %s", _fmt_lamports(vault_lamps))

    if vault_lamps > 0:
        pct = vault_lamps / state.amount * 100 if state.amount else 0
        log.info("  as %% of total escrow: %.1f%%", pct)

    # Summary line
    log.info("")
    log.info("─── Summary ─────────────────────────────────────────────────")
    log.info(
        "  Project %d  |  status: %s  |  escrow: %.6f SOL ($%.2f)  |  vault: %.6f SOL",
        project_id, status_str, amount_sol, amount_usd_val, vault_sol,
    )
    log.info("=" * 64)

    await rpc_client.close()

    return {
        "project_id":     project_id,
        "status":         status_str,
        "amount_sol":     amount_sol,
        "amount_usd":     amount_usd_val,
        "amount_lamports": state.amount,
        "vault_balance_sol":    vault_sol,
        "vault_balance_lamports": vault_lamps,
        "performer":      str(state.performer_wallet),
        "client":         str(state.client_wallet),
        "vault_authority": str(state.vault_authority),
        "fee_receiver":   str(state.fee_receiver),
        "task_id":        state.task_id,
        "task_url":       state.task_url,
        "created_at":     topic.get("contract_created_at"),
        "funded_at":      topic.get("contract_funded_at"),
    }


def _pubkey_from_stored(wallet_json: str | None) -> str:
    """Return pubkey string for a stored Keypair JSON, or '—' if absent."""
    if not wallet_json:
        return "—"
    try:
        kp = keypair_from_json(wallet_json)
        return str(kp.pubkey())
    except Exception:
        return "(parse error)"


# ── CLI entry point ───────────────────────────────────────────────────────────
def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Check the on-chain status of an escrow contract (Localnet)."
    )
    p.add_argument(
        "--project-id", type=int, required=True,
        help="Project (topic) ID from sourcing.db",
    )
    return p


async def _main() -> None:
    setup_logging()
    args = _build_parser().parse_args()
    await check_contract(args.project_id)


if __name__ == "__main__":
    asyncio.run(_main())
