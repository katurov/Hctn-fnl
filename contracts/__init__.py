"""
contracts package – Solana Localnet escrow management scripts.

Setup (run once):
  python contracts/generate_fee_receiver.py

Scripts:
  generate_fee_receiver  – generate shared system fee-collection wallet
  check_fee_receiver     – show balance and DB stats for the fee wallet
  create_contract        – initialise a new escrow contract (performer side)
  fund_contract          – fund an existing contract (client side, creates wallet)
  check_contract         – inspect current on-chain + DB state

Library usage example:
    import asyncio
    from contracts.create_contract    import create_contract
    from contracts.fund_contract      import fund_contract
    from contracts.check_contract     import check_contract
    from contracts.check_fee_receiver import check_fee_receiver

    async def run():
        await create_contract(project_id=42, amount_usd=500.0)
        await fund_contract(project_id=42)
        await check_contract(project_id=42)
        await check_fee_receiver()

    asyncio.run(run())
"""
